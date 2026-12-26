# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for src/git_utils.py — URL detection + SSH clone helper."""
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.git_utils import (
    clone_repo,
    default_clone_dir,
    git_failure_reason,
    is_ssh_url,
    repo_url_problem,
)


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:Viindoo/odoo-semantic-server.git",
        "git@gitlab.example.com:viin/some-addon.git",
        "ssh://git@host/path/repo.git",
        "ssh://git@example.com:2222/repo.git",
    ],
)
def test_is_ssh_url_true(url):
    assert is_ssh_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Viindoo/odoo-semantic-server.git",
        "http://example.com/repo.git",
        "file:///tmp/local-bare.git",
        "/tmp/local-path",
    ],
)
def test_is_ssh_url_false(url):
    assert is_ssh_url(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/odoo/odoo",
        "https://github.com/odoo/odoo.git",
        "http://git.example.com:8080/group/sub/addons.git",
        "https://user@example.com/org/repo",
        "ssh://git@host.example.com/path/repo.git",
        "ssh://host.example.com:2222/repo.git",
        "git@github.com:Viindoo/addons.git",
        "git@github.com:addons",
        "git@[2001:db8::1]:org/addons.git",
    ],
)
def test_the_web_api_registers_remote_git_urls(url, allow_git_hosts):
    allow_git_hosts("github.com", "example.com", "git.example.com", "Host.Example.com.",
                    "2001:db8::1")
    assert repo_url_problem(url) is None


@pytest.mark.parametrize(
    "url",
    [
        "",
        "file:///tmp/repo",
        "/tmp/local-path",
        "local/path",
        "github.com/odoo/odoo",
        "--upload-pack=touch/x",
        "-oProxyCommand=x",
        "ext::sh -c id",
        "ext::sh",
        "HTTPS://github.com/odoo/odoo",
        "git://github.com/odoo/odoo",
        "deploy@github.com:org/repo",
        "https://github.com/odoo/odoo repo",
        "https://github.com/odoo/odoo\trepo",
        "https://github.com/odoo/odoo\x00",
        "https://github.com",
        "https://github.com/",
        "https:///org/repo",
        "https://github.com:port/org/repo",
        "https://[broken/org/repo",
        "ssh://-oProxyCommand=x/repo",
        "ssh://git@-oProxyCommand=x/repo",
        "git@-oProxyCommand=x:repo",
        "git@host:",
        "https://github.com/org/..",
        "https://github.com/org/.",
        "https://github.com/org/..git",
        "https://github.com/org/...git",
        "https://github.com/org/.git",
        "git@host:..",
        "git@host:?x",
    ],
)
def test_the_web_api_refuses_every_other_url_in_one_line(url, allow_git_hosts):
    allow_git_hosts("github.com", "host", "localhost", "ext")  # so the form decides
    problem = repo_url_problem(url)
    assert problem and "\n" not in problem


@pytest.mark.parametrize(
    "url",
    ["https://host/org/..", "https://host/org/.", "git@host:org/..git", "file:///a/.."],
)
def test_no_url_gets_a_clone_directory_outside_its_profile_directory(url):
    with pytest.raises(ValueError, match="clone directory"):
        default_clone_dir("p", url)


def test_clone_repo_passes_the_url_as_an_argument_never_as_an_option(tmp_path):
    url = "--upload-pack=touch should-not-run"
    with patch("src.git_utils.subprocess.run") as run:
        clone_repo(url, "17.0", tmp_path / "t", private_key_pem=None, timeout=5)

    argv = run.call_args.args[0]
    assert argv[argv.index("--") + 1:] == [url, str(tmp_path / "t")]


def test_computing_a_clone_directory_creates_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    default_clone_dir("p", "https://example.invalid/o/repo.git")

    assert list(tmp_path.iterdir()) == []


def test_default_clone_dir_format(tmp_path, monkeypatch):
    # Redirect HOME so we don't pollute the real ~/.local/share
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    p = default_clone_dir("viindoo17", "git@github.com:odoo/odoo.git")
    assert p == tmp_path / ".local/share/odoo-semantic-mcp/clones/viindoo17/odoo"

    p2 = default_clone_dir("p", "https://example.com/Viin/some-addon")
    assert p2.name == "some-addon"


@pytest.mark.parametrize(
    "url,expected_slug",
    [
        ("git@github.com:odoo/odoo.git?token=abc", "odoo"),
        ("https://example.com/Viin/some-addon.git#readme", "some-addon"),
        ("ssh://git@host/path/repo.git?ref=main", "repo"),
        ("git@host:org/repo", "repo"),  # no .git, no query — regression guard
        ("git@github.com:org/repo.git#fragment", "repo"),  # fragment without query
    ],
)
def test_default_clone_dir_strips_query_and_fragment(tmp_path, monkeypatch, url, expected_slug):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    p = default_clone_dir("p", url)
    assert p.name == expected_slug, f"URL={url} → got {p.name}, expected {expected_slug}"


def test_clone_repo_ssh_writes_tmp_then_cleans(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    target = tmp_path / "out"
    captured_env = {}
    captured_argv = []
    captured_tmp_path = []

    def fake_run(cmd, env=None, check=True, timeout=600, stderr=None):
        captured_env.update(env)
        captured_argv.extend(cmd)
        # Capture key file path BEFORE clone_repo's finally cleanup runs.
        gsc = env.get("GIT_SSH_COMMAND", "")
        import re

        m = re.search(r"-i (\S+)", gsc)
        if m:
            captured_tmp_path.append(m.group(1))
            assert os.path.exists(m.group(1))
            assert oct(os.stat(m.group(1)).st_mode & 0o777) == "0o600"
        # Don't actually run git
        return MagicMock(returncode=0)

    with patch("src.git_utils.subprocess.run", side_effect=fake_run):
        clone_repo(
            "git@example.com:org/repo.git",
            "main",
            target,
            private_key_pem=b"fake-pem-bytes",
        )

    # GIT_SSH_COMMAND set with the tmp key path + StrictHostKeyChecking=yes +
    # project-local known_hosts (ADR-0035 D3: pinned keys, no TOFU).
    assert "GIT_SSH_COMMAND" in captured_env
    gsc = captured_env["GIT_SSH_COMMAND"]
    assert "-i " in gsc
    # ADR-0035 D3: StrictHostKeyChecking=yes replaces accept-new.
    assert "StrictHostKeyChecking=yes" in gsc
    assert "accept-new" not in gsc
    assert "UserKnownHostsFile=" in gsc
    # Verify project-local known_hosts path (not ~/.ssh/known_hosts)
    assert "odoo-semantic-mcp" in gsc

    # Key path NOT in argv (D2)
    for piece in captured_argv:
        assert "osm-ssh-" not in piece, f"key path leaked into argv: {piece}"

    # Tempfile cleaned up after function returns
    assert captured_tmp_path  # we did capture
    assert not os.path.exists(captured_tmp_path[0]), "tmp key file leaked"


def test_clone_repo_cleans_tmp_on_subprocess_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    target = tmp_path / "out"
    captured_tmp_path = []

    def fake_run(cmd, env=None, check=True, timeout=600, stderr=None):
        gsc = env.get("GIT_SSH_COMMAND", "")
        import re

        m = re.search(r"-i (\S+)", gsc)
        if m:
            captured_tmp_path.append(m.group(1))
        raise subprocess.CalledProcessError(128, cmd)

    with patch("src.git_utils.subprocess.run", side_effect=fake_run):
        with pytest.raises(subprocess.CalledProcessError):
            clone_repo(
                "git@example.com:org/repo.git",
                "main",
                target,
                private_key_pem=b"key",
            )

    # Even on subprocess failure, tempfile cleaned up (D3 try/finally)
    assert captured_tmp_path
    assert not os.path.exists(captured_tmp_path[0]), "tmp key leak on failure"


def test_clone_repo_file_url_integration(tmp_path):
    """End-to-end: clone a file:// URL bare repo into tmpdir. No SSH; key is None."""
    # Create a work repo with a commit, then clone it as bare source.
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(
        ["git", "-C", str(work), "init", "--initial-branch=main"],
        check=True,
        capture_output=True,
    )
    (work / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(work),
            "-c",
            "user.email=test@x",
            "-c",
            "user.name=test",
            "commit",
            "-m",
            "init",
        ],
        check=True,
        capture_output=True,
    )

    # Clone as bare (acts as the "remote" bare repo)
    src_repo = tmp_path / "source-bare.git"
    subprocess.run(
        ["git", "clone", "--bare", str(work), str(src_repo)],
        check=True,
        capture_output=True,
    )

    # Now clone into target via clone_repo()
    target = tmp_path / "target"
    clone_repo(
        url=f"file://{src_repo}",
        branch="main",
        target_dir=target,
        private_key_pem=None,
    )
    assert (target / "README.md").read_text() == "hello"


# --- why a clone or fetch failed: git's own line ------------------------------


def _fail(cmd: list[str], stderr: str) -> subprocess.CalledProcessError:
    return subprocess.CalledProcessError(128, cmd, stderr=stderr.encode())


_CLONE = ["git", "clone", "--branch", "20.0", "--", "git@host:o/r.git", "/srv/x"]
_DENIED = "fatal: Could not read from remote repository.\n"
_ADVICE = (
    "\nPlease make sure you have the correct access rights\nand the repository exists.\n"
)


@pytest.mark.parametrize("stderr,reason", [
    (
        "Cloning into '/srv/x'...\n"
        "fatal: Remote branch 20.0 not found in upstream origin\n",
        "fatal: Remote branch 20.0 not found in upstream origin",
    ),
    (
        "Cloning into '/srv/x'...\ngit@host: Permission denied (publickey).\n"
        + _DENIED + _ADVICE,
        "git@host: Permission denied (publickey).",
    ),
    (
        "ssh: Could not resolve hostname host: Name or service not known\n"
        + _DENIED + _ADVICE,
        "ssh: Could not resolve hostname host: Name or service not known",
    ),
    (
        "No ED25519 host key is known for host and you have requested strict checking.\n"
        "Host key verification failed.\n" + _DENIED + _ADVICE,
        "Host key verification failed.",
    ),
    (
        "ERROR: Repository not found.\n" + _DENIED + _ADVICE,
        "ERROR: Repository not found.",
    ),
    (
        "error: RPC failed; curl 92 HTTP/2 stream 0 was not closed cleanly\n"
        "fatal: early EOF\nfatal: fetch-pack: invalid index-pack output\n",
        "error: RPC failed; curl 92 HTTP/2 stream 0 was not closed cleanly",
    ),
    # git gave nothing more specific: its own summary, not the advice after it
    (_DENIED + _ADVICE, _DENIED.strip()),
    ("", "git clone failed without saying why; see the log of the run"),
])
def test_the_reason_of_a_git_failure_is_the_line_that_says_why(stderr, reason):
    assert git_failure_reason(_fail(_CLONE, stderr)) == reason


def test_the_reason_of_a_git_failure_carries_no_url_secret():
    reason = git_failure_reason(_fail(
        ["git", "-C", "/srv/x", "fetch"],
        "fatal: unable to access "
        "'https://bot:ghp_SE@CRET@host/o/r.git?access_token=TOPSECRET': 403\n",
    ))
    assert "SE@CRET" not in reason and "CRET@host" not in reason
    assert "TOPSECRET" not in reason
    assert "https://***@host/o/r.git?***" in reason and reason.endswith("403")


def test_a_git_command_that_hangs_is_named_without_its_command_line():
    exc = subprocess.TimeoutExpired(
        ["git", "-C", "/srv/x", "fetch", "https://u:pw@host/r"], 600,
    )
    assert git_failure_reason(exc) == "git fetch did not finish within 600 seconds"


def test_a_missing_branch_fails_with_gits_words_and_git_still_prints_them(tmp_path, capfd):
    bare = tmp_path / "r.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)

    with pytest.raises(subprocess.CalledProcessError) as caught:
        clone_repo(f"file://{bare}", "20.0", tmp_path / "co", private_key_pem=None,
                   timeout=60)

    reason = git_failure_reason(caught.value)
    assert reason == "fatal: Remote branch 20.0 not found in upstream origin"
    printed = capfd.readouterr().err
    assert "Cloning into" in printed and reason in printed, "git's full output, as before"


def test_git_is_asked_for_untranslated_messages(tmp_path, monkeypatch):
    """The reason is picked out by git's English markers."""
    monkeypatch.setenv("LC_ALL", "vi_VN.UTF-8")
    with patch("src.git_utils.subprocess.run") as run:
        clone_repo("https://example.invalid/o/r", "17.0", tmp_path / "co",
                   private_key_pem=None, timeout=5)

    assert run.call_args.kwargs["env"]["LC_ALL"] == "C"


def test_an_unreachable_remote_fails_with_gits_words(tmp_path):
    with pytest.raises(subprocess.CalledProcessError) as caught:
        clone_repo(f"file://{tmp_path}/nowhere.git", "20.0", tmp_path / "co",
                   private_key_pem=None, timeout=60)

    reason = git_failure_reason(caught.value)
    assert reason.startswith("fatal:") and "nowhere.git" in reason
    assert "does not appear to be a git repository" in reason

