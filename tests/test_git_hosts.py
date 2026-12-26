# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which hosts OSM's git talks to (ADR-0035 D7). Business rules protected:

* The setting ``indexer.git_allowed_hosts`` decides; by default it names the
  forges whose SSH keys are pinned, and nothing on the server's own network.
* It is asked again whenever OSM clones or fetches for a row, so a row stored
  before, or by the command line, does not get past it. No connection is made.
* git follows no HTTP redirect: an allowed host cannot send it to another one.
* A checkout registered by path is its admin's and is fetched as before.

No database: the ``repos`` rows are a fake store, the remotes are real HTTP
servers and ``file://`` repositories.
"""
from __future__ import annotations

import contextlib
import http.server
import subprocess
import threading
from pathlib import Path

import pytest

from src import clone_ops
from src.git_utils import (
    ALLOWED_HOSTS_SETTING,
    PINNED_KNOWN_HOSTS,
    clone_repo,
    default_clone_dir,
    git_host_problem,
    refresh_repo,
)
from src.indexer.pipeline_repo import refresh_before_scan
from src.settings_registry import SETTINGS_CATALOGUE

BRANCH = "17.0"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@e.x", *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


# --- the rule ----------------------------------------------------------------------


def test_the_default_hosts_are_the_forges_whose_ssh_keys_are_pinned():
    (setting,) = [s for s in SETTINGS_CATALOGUE if s.key == ALLOWED_HOSTS_SETTING]
    pinned = {line.split()[0] for line in PINNED_KNOWN_HOSTS.splitlines()
              if line and not line.startswith("#")}
    assert set(setting.default_value) == pinned
    assert git_host_problem("git@github.com:org/addons.git") is None


@pytest.mark.parametrize("url", [
    "https://github.com/o/r.git", "HTTPS://GitHub.com/o/r", "https://github.com./o/r",
    "http://github.com:8080/o/r", "https://u:p%40x@github.com/o/r",
    "ssh://git@github.com:22/o/r", "git@github.com:o/r.git", "github.com:o/r.git",
])
def test_a_url_on_an_allowed_host_is_cloned(url, allow_git_hosts):
    allow_git_hosts("github.com")
    assert git_host_problem(url) is None


@pytest.mark.parametrize("url", [
    "https://127.0.0.1/o/r", "https://[::1]/o/r", "http://2130706433/o/r",
    "https://169.254.169.254/latest/r", "https://github.com.evil.example/o/r",
    "https://evil.example/github.com/r", "git@evil.example:github.com/r",
    # which host it is depends on who parses it
    "https://github.com@evil.example/o/r", "https://evil.example\\@github.com/o/r",
    "https://github.com\\@evil.example/o/r", "https://a@evil.example@github.com/o/r",
    "https://evil.example#@github.com/o/r",
    # git decodes an ssh:// URL first: ssh is handed the host before the "%2F"
    "ssh://evil.example%2F@github.com/o/r", "ssh://127.0.0.1:8003%2f@github.com/o/r",
    "ssh://git%40evil.example@github.com/o/r", "git@github.com%2f:o/r",
    # and it looks for "@[" in the whole URL: ssh is handed what stands there
    "ssh://github.com/a@[127.0.0.1]:8003/repo", "ssh://github.com/a%40%5B127.0.0.1%5D/repo",
    "git@github.com:o/x@[127.0.0.1]:repo", "ssh://git@github.com/o/r@v1",
    # nothing git should be handed at all
    "ext::sh -c id", "ext::sh -c 'x https://github.com/'", "https:///o/r", "", "o/r",
    # this machine
    "/srv/other-tenant", "file:///srv/other-tenant", "file://github.com/srv/other-tenant",
])
def test_a_url_on_any_other_host_is_not(url, allow_git_hosts):
    allow_git_hosts("github.com")
    problem = git_host_problem(url)
    assert problem and ALLOWED_HOSTS_SETTING in problem and "\n" not in problem


def test_local_repositories_are_the_host_localhost(allow_git_hosts):
    allow_git_hosts("localhost")
    assert git_host_problem("file:///srv/x.git") is None
    assert git_host_problem("/srv/x.git") is None


# --- asked again at every clone and fetch ---------------------------------------------


class _Repos:
    def __init__(self, row: dict) -> None:
        self.row = row

    def list_repos(self):
        return [dict(self.row)]

    def get_repo_by_id(self, _id):
        return dict(self.row)

    def set_clone_status(self, _id, status, error_msg=None):
        self.row.update(clone_status=status, clone_error_msg=error_msg)

    def reset_repo_head_sha(self, _id):
        self.row["head_sha"] = None

    def update_repo_local_path(self, _id, local_path):
        self.row["local_path"] = local_path


@pytest.fixture
def register(tmp_path, monkeypatch):
    """``register(url)``: the row the command line stores (no rule on its URL)."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    def add(url: str, **values) -> _Repos:
        store = _Repos({
            "id": 7, "url": url, "branch": BRANCH, "ssh_key_id": None, "head_sha": None,
            "clone_status": "manual", "local_path": str(default_clone_dir("p", url)), **values,
        })
        monkeypatch.setattr("src.db.pg.repo_store", lambda: store)
        return store

    return add


def _clone(store: _Repos) -> clone_ops.CloneOutcome:
    return clone_ops.ensure_checkout(
        store.get_repo_by_id(7), profile_name="p",
        lock=lambda _id: contextlib.nullcontext(), dir_lock=lambda _d: contextlib.nullcontext(),
    )


@contextlib.contextmanager
def _http(answer):
    """A server on 127.0.0.1; yields ``(port, [request paths])``."""
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server's name
            asked.append(self.path)
            answer(self)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server.server_address[1], asked
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def _not_found(handler) -> None:
    handler.send_error(404)


def test_a_row_on_another_host_is_never_cloned(register, allow_git_hosts):
    with _http(_not_found) as (port, asked):
        store = register(f"http://127.0.0.1:{port}/org/addons.git")
        allow_git_hosts("github.com")
        refused = _clone(store)
        nothing_asked = list(asked)
        allow_git_hosts("127.0.0.1")
        _clone(store)

    assert refused.outcome == clone_ops.OUTCOME_MISCONFIGURED
    assert ALLOWED_HOSTS_SETTING in refused.error
    assert nothing_asked == [], "no connection is made"
    assert asked, "allowed by the setting, it is contacted"


def _upstream(tmp_path: Path) -> tuple[Path, str]:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", BRANCH)
    (work / "file").write_text("1")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "one")
    return work, f"file://{work}"


def test_a_host_taken_off_the_setting_is_not_fetched_any_more(
    tmp_path, register, allow_git_hosts,
):
    work, url = _upstream(tmp_path)
    store = register(url)
    allow_git_hosts("localhost")
    assert _clone(store).ok
    checkout = Path(store.row["local_path"])
    before = _git(checkout, "rev-parse", "HEAD")
    _git(work, "commit", "-q", "--allow-empty", "-m", "two")

    allow_git_hosts("github.com")
    cause = refresh_before_scan(store.get_repo_by_id(7))
    by_hand = _clone(store)

    assert ALLOWED_HOSTS_SETTING in cause and ALLOWED_HOSTS_SETTING in by_hand.error
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert store.row["clone_status"] == "cloned", "the finished clone stays the checkout"

    allow_git_hosts("localhost")
    assert refresh_before_scan(store.get_repo_by_id(7)) is None
    assert _git(checkout, "rev-parse", "HEAD") == _git(work, "rev-parse", "HEAD")


def test_a_checkout_registered_by_path_is_fetched_from_wherever_its_admin_put_it(
    tmp_path, register, allow_git_hosts,
):
    work, url = _upstream(tmp_path)
    mine = tmp_path / "mine"
    subprocess.run(["git", "clone", "-q", url, str(mine)], check=True)
    _git(mine, "branch", "-q", "-m", "local-name")
    _git(work, "commit", "-q", "--allow-empty", "-m", "two")
    store = register(url, local_path=str(mine))
    allow_git_hosts("github.com")

    assert refresh_before_scan(store.get_repo_by_id(7)) is None

    assert _git(mine, "rev-parse", "HEAD") == _git(work, "rev-parse", "HEAD")
    assert _git(mine, "symbolic-ref", "--short", "HEAD") == "local-name"
    assert clone_ops.other_branch_on_disk(store.row) is None


# --- redirects and other ways to another host --------------------------------------------


@pytest.fixture
def redirecting():
    """``(url of the redirecting server, requests the target got)``."""
    with _http(_not_found) as (internal, asked):
        def redirect(handler):
            handler.send_response(302)
            handler.send_header("Location", f"http://localhost:{internal}{handler.path}")
            handler.send_header("Content-Length", "0")
            handler.end_headers()

        with _http(redirect) as (port, _first):
            yield f"http://127.0.0.1:{port}/org/addons.git", asked


def test_a_clone_follows_no_redirect(tmp_path, redirecting):
    url, asked = redirecting
    with pytest.raises(subprocess.CalledProcessError) as caught:
        clone_repo(url, BRANCH, tmp_path / "co", private_key_pem=None, timeout=60)

    assert asked == []
    reason = clone_ops.failure_reason(caught.value)
    assert "302" in reason and "follows no redirect" in reason


def test_a_fetch_follows_no_redirect(tmp_path, redirecting):
    url, asked = redirecting
    work, _url = _upstream(tmp_path)
    _git(work, "remote", "add", "origin", url)

    with pytest.raises(subprocess.CalledProcessError):
        refresh_repo(work, BRANCH, private_key_pem=None, timeout=60)

    assert asked == []


def test_git_lfs_downloads_nothing(tmp_path, monkeypatch):
    """Its server is named by ``.lfsconfig``, a file of the repository."""
    said = tmp_path / "said"
    config = tmp_path / "gitconfig"
    config.write_text(
        f'[filter "lfs"]\n\tsmudge = "sh -c \'echo $GIT_LFS_SKIP_SMUDGE >> {said}; cat\'"\n'
    )
    work, url = _upstream(tmp_path)
    (work / ".gitattributes").write_text("*.bin filter=lfs\n")
    (work / "x.bin").write_text("pointer")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "lfs")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    # A machine with git-lfs installed names its own filter in the system file.
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    clone_repo(url, BRANCH, tmp_path / "co", private_key_pem=None, timeout=60)
    (work / "x.bin").write_text("pointer 2")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "lfs 2")
    said_at_clone = said.read_text().split()
    said.unlink()
    refresh_repo(tmp_path / "co", BRANCH, private_key_pem=None, timeout=60)

    assert said_at_clone and set(said_at_clone) == {"1"}
    assert set(said.read_text().split()) == {"1"}
