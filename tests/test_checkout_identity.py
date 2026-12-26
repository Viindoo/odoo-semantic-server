# SPDX-License-Identifier: AGPL-3.0-or-later
"""A clone directory is a repository's checkout only when that repository's own
clone finished there, or it was indexed from there. Business rules protected:

* After the URL or the branch of a cloned repository is edited, the next index
  run brings the checkout to it and indexes it; nobody touches the server. A
  branch change is made in the clone, without cloning again. Code of the old URL
  or branch is never indexed as the new one.
* That index is a full one, whoever switched the checkout and however many runs
  failed in between.
* A checkout a repository has used stays its checkout, however its last clone or
  fetch ended.
* A clone that fails, or is killed, leaves the disk as it was: the clone directory
  changes only when the new clone is complete.
* A repository never indexes, refreshes or deletes a directory another one
  records as its checkout; it says so in one line.
* A directory no repository records is never adopted (it was cloned with
  somebody else's key): it is replaced by a clone made for the new repository,
  or the new repository has no checkout.
* A clone in progress is no checkout for any reader. An index run that meets it
  waits, then indexes the finished clone; when the wait runs out the repository
  is reported as not indexed and the run needs attention.

Real git over ``file://`` remotes, real PostgreSQL rows and advisory locks; the
index runs also write a throwaway Neo4j.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import psycopg2
import pytest

from src import clone_ops
from src.git_utils import default_clone_dir
from src.indexer import pipeline_repo
from src.indexer.pipeline_repo import RepoCheckoutUnavailable, _ensure_repo_checkout
from tests._lifecycle_repo import (
    GitRepo,
    V,
    assert_gone,
    assert_live,
    module_node,
    repo_row,
    run,
    run_git,
    write_module,
)
from tests.conftest import get_test_dsn

pytestmark = pytest.mark.postgres

PROFILE = "ident_99"


@pytest.fixture
def pg(clean_pg, tmp_path, monkeypatch, allow_git_hosts):
    """Migrated database; the clones folder is in ``tmp_path``."""
    from src.db.migrate import run_migrations

    run_migrations(clean_pg)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    allow_git_hosts("localhost")
    return clean_pg


@pytest.fixture
def graph(pg, clean_neo4j):
    return clean_neo4j


def _store():
    from src.db.pg import repo_store

    return repo_store()


def _origin(tmp_path: Path, group: str, name: str, *modules: str) -> GitRepo:
    repo = GitRepo(tmp_path / group, name)
    for module in modules:
        write_module(repo, module)
    repo.commit("add")
    return repo


def _url(repo: GitRepo) -> str:
    """The remote under a URL ending in the repository's name."""
    link = repo.origin.parent / "remote" / f"{repo.path.name}.git"
    if not link.is_symlink():
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(repo.origin)
    return f"file://{link}"


def _profile(name: str = PROFILE) -> int:
    return _store().add_profile(name, V, shared=True)


def _add(profile_id: int, url: str, branch: str = V) -> int:
    """Registered as the Web API does it: not cloned yet."""
    profile = _store().get_profile_by_id(profile_id)
    return _store().add_repo(
        profile_id, url, branch, str(default_clone_dir(profile["name"], url)),
    )


def _checkout(pg, repo_id: int, *, refresh: bool = True) -> dict:
    """The step of an index run that gives the repository its checkout."""
    row = _store().get_repo_by_id(repo_id)
    _ensure_repo_checkout(row, pg, refresh=refresh, profile_name=row["profile_name"])
    return row


def _state(repo_id: int) -> str:
    """What the repository listing shows."""
    from src.web_ui.helpers.index_runs import checkout_states

    return checkout_states([_store().get_repo_by_id(repo_id)])[repo_id]


@contextlib.contextmanager
def _session():
    conn = psycopg2.connect(get_test_dsn())
    conn.autocommit = True
    try:
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def _another_git_operation(repo_id: int):
    with _session() as conn, clone_ops.repo_git_lock(conn, repo_id):
        yield


# --- an edited URL ---------------------------------------------------------------


@pytest.mark.neo4j
@pytest.mark.parametrize("new_name", ["addons", "extras"])
def test_an_edited_url_is_cloned_and_indexed_by_the_next_run(pg, graph, tmp_path, new_name):
    old = _origin(tmp_path, "a", "addons", "viin_ident_old", "viin_ident_both")
    new = _origin(tmp_path, "b", new_name, "viin_ident_new", "viin_ident_both")
    rid = _add(_profile(), _url(old))
    assert not run(pg, PROFILE)["lifecycle"]["needs_attention"]
    assert_live(graph, pg, "viin_ident_old")
    assert _state(rid) == "present"

    _store().update_repo(rid, url=_url(new))
    assert _state(rid) == "missing", "the clone on disk is of the old URL"
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert not lifecycle["needs_attention"], lifecycle
    row = repo_row(pg, rid)
    checkout = Path(row["local_path"])
    assert checkout == default_clone_dir(PROFILE, _url(new))
    assert run_git(checkout, "config", "remote.origin.url") == _url(new)
    assert list(checkout.parent.iterdir()) == [checkout], "the old clone is gone"
    assert row["head_sha"] == new.head() and _state(rid) == "present"
    assert_live(graph, pg, "viin_ident_new")
    assert_live(graph, pg, "viin_ident_both")
    assert_gone(graph, pg, "viin_ident_old")
    assert not run(pg, PROFILE)["lifecycle"]["needs_attention"], "and it stays healthy"


@pytest.mark.neo4j
def test_a_repository_moved_to_another_name_is_indexed_under_it(pg, graph, tmp_path):
    """The very commit indexed before, at a URL of another name: the modules
    carry the repository's name, so nothing may be skipped as unchanged."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_moved")
    rid = _add(_profile(), _url(repo))
    run(pg, PROFILE)
    assert module_node(graph, "viin_ident_moved")["repo"] == "addons"
    moved = tmp_path / "a" / "remote" / "renamed.git"
    moved.symlink_to(repo.origin)

    _store().update_repo(rid, url=f"file://{moved}")
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert not lifecycle["needs_attention"], lifecycle
    assert module_node(graph, "viin_ident_moved")["repo"] == "renamed"


def test_a_url_edited_to_a_remote_that_fails_never_leaves_the_old_code(pg, tmp_path):
    old = _origin(tmp_path, "a", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(old))
    _checkout(pg, rid)

    _store().update_repo(rid, url=f"file://{tmp_path}/nowhere/addons.git")
    for _night in range(2):
        with pytest.raises(RepoCheckoutUnavailable, match="does not appear to be a git repo"):
            _checkout(pg, rid)
        assert _state(rid) == "missing"

    _store().update_repo(rid, url=_url(old))
    _checkout(pg, rid)
    assert _state(rid) == "present"


# --- an edited branch --------------------------------------------------------------


def _branch(repo: GitRepo, name: str, *modules: str, remove: tuple[str, ...] = ()) -> str:
    """Push branch *name*, one commit ahead of the main one."""
    run_git(repo.path, "checkout", "-q", "-b", name)
    for module in modules:
        write_module(repo, module)
    for module in remove:
        repo.rm(module)
    run_git(repo.path, "add", "-A")
    run_git(repo.path, "commit", "-q", "--allow-empty", "-m", name)
    run_git(repo.path, "push", "-q", "origin", f"HEAD:refs/heads/{name}")
    head = repo.head()
    run_git(repo.path, "checkout", "-q", repo.branch)
    return head


@pytest.mark.neo4j
def test_an_edited_branch_is_fetched_into_the_clone_and_indexed(pg, graph, tmp_path):
    repo = _origin(tmp_path, "a", "addons", "viin_ident_main", "viin_ident_both")
    dev_head = _branch(repo, f"{V}-dev", "viin_ident_dev", remove=("viin_ident_main",))
    rid = _add(_profile(), _url(repo))
    run(pg, PROFILE)
    checkout = Path(repo_row(pg, rid)["local_path"])
    clone = (checkout / ".git").stat().st_ino

    _store().update_repo(rid, branch=f"{V}-dev")
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert not lifecycle["needs_attention"], lifecycle
    assert repo_row(pg, rid)["head_sha"] == dev_head
    assert (checkout / ".git").stat().st_ino == clone, "the clone is reused"
    assert_live(graph, pg, "viin_ident_dev")
    assert_live(graph, pg, "viin_ident_both")
    assert_gone(graph, pg, "viin_ident_main")

    _store().update_repo(rid, branch=V)
    write_module(repo, "viin_ident_later")
    main_head = repo.commit("later")
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert not lifecycle["needs_attention"], lifecycle
    assert repo_row(pg, rid)["head_sha"] == main_head
    assert_live(graph, pg, "viin_ident_later")
    assert_live(graph, pg, "viin_ident_main")
    assert_gone(graph, pg, "viin_ident_dev")


@pytest.mark.neo4j
def test_a_branch_of_another_odoo_version_moves_every_module(pg, graph, tmp_path):
    """The two branches are the same commit: nothing changed but the version."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_ver")
    run_git(repo.path, "push", "-q", "origin", "HEAD:refs/heads/97.0")
    rid = _add(_profile(), _url(repo), branch="97.0")
    try:
        run(pg, PROFILE)
        assert module_node(graph, "viin_ident_ver") is None, f"nothing is at {V} yet"

        _store().update_repo(rid, branch=V)
        run(pg, PROFILE)

        assert_live(graph, pg, "viin_ident_ver")
    finally:
        with graph.session() as session:
            session.run("MATCH (n {odoo_version: '97.0'}) DETACH DELETE n")


@pytest.mark.neo4j
def test_a_branch_that_cannot_be_fetched_is_reported_and_the_old_one_not_indexed(
    pg, graph, tmp_path,
):
    repo = _origin(tmp_path, "a", "addons", "viin_ident_main")
    rid = _add(_profile(), _url(repo))
    run(pg, PROFILE)
    indexed = repo_row(pg, rid)["head_sha"]
    write_module(repo, "viin_ident_later")
    repo.commit("later")

    _store().update_repo(rid, branch=f"{V}-typo")
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert lifecycle["needs_attention"]
    (line,) = lifecycle["unavailable_repos"]
    assert f"'{V}'" in line and f"'{V}-typo'" in line and "couldn't find remote ref" in line
    assert indexed and repo_row(pg, rid)["head_sha"] is None, "nothing of it is indexed"
    offline = run(pg, PROFILE, refresh=False)["lifecycle"]
    assert "--no-fetch" in offline["unavailable_repos"][0]

    _branch(repo, f"{V}-typo")
    assert not run(pg, PROFILE)["lifecycle"]["needs_attention"], "it heals by itself"


def test_a_branch_whose_name_nests_in_the_old_one_is_fetched(pg, tmp_path):
    """git keeps no ``dev`` next to ``dev/two``; the remote has replaced it."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_main")
    _branch(repo, "dev")
    rid = _add(_profile(), _url(repo), branch="dev")
    _checkout(pg, rid)
    run_git(repo.path, "push", "-q", "origin", ":refs/heads/dev")
    run_git(repo.path, "branch", "-q", "-D", "dev")
    head = _branch(repo, "dev/two", "viin_ident_two")

    _store().update_repo(rid, branch="dev/two")
    row = _store().get_repo_by_id(rid)

    assert pipeline_repo.refresh_before_scan(row, pg) is None
    assert run_git(Path(row["local_path"]), "rev-parse", "HEAD") == head
    assert clone_ops.other_branch_on_disk(row) is None


def test_the_audit_does_not_judge_the_previous_branch(pg, tmp_path):
    from src.indexer.lifecycle_audit import _audit_repo

    repo = _origin(tmp_path, "a", "addons", "viin_ident_main")
    rid = _add(_profile(), _url(repo))
    _checkout(pg, rid)

    _store().update_repo(rid, branch=f"{V}-dev")
    entry, _head = _audit_repo(
        _store().get_repo_by_id(rid), conn=pg, store=None, writer=None)

    assert entry["next_run"] == "not_cloned"
    assert f"'{V}'" in entry["attention"][0] and f"'{V}-dev'" in entry["attention"][0]


# --- whose directory it is -----------------------------------------------------------


def test_a_directory_another_repository_records_is_left_alone(pg, tmp_path):
    """A profile was renamed; another one takes the freed name and the same URL."""
    url = _url(_origin(tmp_path, "a", "addons", "viin_ident_x"))
    first_profile = _profile()
    first = _add(first_profile, url)
    checkout = Path(_checkout(pg, first)["local_path"])
    (checkout / "theirs").write_text("live")
    _store().update_profile(first_profile, name="ident_renamed")
    newcomer = _add(_profile(), url)
    assert _store().get_repo_by_id(newcomer)["local_path"] == str(checkout)
    assert _state(newcomer) == "missing"

    with pytest.raises(RepoCheckoutUnavailable) as caught:
        _checkout(pg, newcomer)

    assert f"another repository (id={first})" in caught.value.cause
    assert "\n" not in caught.value.cause
    row = _store().get_repo_by_id(newcomer)
    assert row["clone_status"] == "error" and f"id={first}" in row["clone_error_msg"]
    assert _state(newcomer) == "missing"
    assert (checkout / "theirs").read_text() == "live"
    assert _state(first) == "present"
    assert _checkout(pg, first)["local_path"] == str(checkout)


def test_a_directory_no_repository_records_is_replaced_never_adopted(pg, tmp_path):
    """The first owner's profile is gone, its clone is still on the disk."""
    origin = _origin(tmp_path, "a", "addons", "viin_ident_x")
    url = _url(origin)
    first_profile = _profile()
    checkout = Path(_checkout(pg, _add(first_profile, url))["local_path"])
    (checkout / "theirs").write_text("left behind")
    _store().delete_profile(first_profile)
    newcomer = _add(_profile(), url)
    assert _state(newcomer) == "missing"

    assert _checkout(pg, newcomer)["local_path"] == str(checkout)

    assert not (checkout / "theirs").exists()
    assert (checkout / "viin_ident_x" / "__manifest__.py").is_file()
    assert _state(newcomer) == "present"


def test_a_newcomer_without_access_gets_no_checkout_from_the_leftover(pg, tmp_path):
    origin = _origin(tmp_path, "a", "addons", "viin_ident_x")
    url = _url(origin)
    first_profile = _profile()
    _checkout(pg, _add(first_profile, url))
    _store().delete_profile(first_profile)
    newcomer = _add(_profile(), url)
    shutil.rmtree(origin.origin)  # the newcomer's own clone cannot reach it

    with pytest.raises(RepoCheckoutUnavailable, match="clone failed"):
        _checkout(pg, newcomer)

    assert _state(newcomer) == "missing"


def test_a_failed_fetch_by_the_cloner_keeps_the_finished_clone(pg, tmp_path):
    origin = _origin(tmp_path, "a", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(origin))
    checkout = Path(_checkout(pg, rid)["local_path"])
    shutil.rmtree(origin.origin)

    outcome = clone_ops.ensure_checkout(  # python -m src.cloner --repo-id N
        _store().get_repo_by_id(rid), profile_name=PROFILE,
        lock=lambda repo_id: clone_ops.repo_git_lock(pg, repo_id),
        dir_lock=lambda target: clone_ops.checkout_dir_lock(pg, target),
    )

    assert outcome.outcome == clone_ops.OUTCOME_FAILED
    assert _state(rid) == "present"
    assert (checkout / "viin_ident_x" / "__manifest__.py").is_file()


@pytest.fixture(params=["clone directory", "profile directory"])
def moved(request, pg, tmp_path):
    """A repository's clone, moved by an operator to another disk and linked from
    the clones folder: ``(row id, url, the real directory, the link)``."""
    url = _url(_origin(tmp_path, "a", "addons", "viin_ident_x"))
    rid = _add(_profile(), url)
    checkout = Path(_checkout(pg, rid)["local_path"])
    link = checkout if request.param == "clone directory" else checkout.parent
    disk = tmp_path / "disk" / link.name
    disk.parent.mkdir()
    shutil.move(link, disk)
    link.symlink_to(disk)
    (checkout / "theirs").write_text("x")
    return rid, url, checkout.resolve(), link


def test_a_clone_moved_behind_a_symlink_stays_the_checkout(pg, moved):
    rid, _url_, real, _link = moved
    row = _checkout(pg, rid)

    assert _state(rid) == "present"
    assert pipeline_repo.refresh_before_scan(row, pg) is None
    assert (real / "theirs").exists()


def test_what_a_symlink_leads_to_is_neither_adopted_nor_removed(pg, moved):
    """Its owner is gone; it lies outside the clones folder, so an operator decides."""
    rid, url, real, link = moved
    _store().delete_profile(_store().get_repo_by_id(rid)["profile_id"])
    newcomer = _add(_profile(), url)
    assert _state(newcomer) == "missing"

    with pytest.raises(RepoCheckoutUnavailable, match="not a plain directory"):
        _checkout(pg, newcomer)

    assert link.is_symlink() and (real / "theirs").read_text() == "x"


def test_a_preset_naming_a_clone_directory_registers_it_as_the_checkout(pg, tmp_path):
    """The admin says this directory is the repository's checkout: the next run
    must not take it for a leftover and clone over it."""
    from src.manager.__main__ import _cmd_apply_preset_write

    origin = _origin(tmp_path, "a", "addons", "viin_ident_x")
    url = _url(origin)
    managed = default_clone_dir(PROFILE, url)
    subprocess.run(["git", "clone", "-q", "-b", V, url, str(managed)], check=True)
    (managed / "mine").write_text("x")

    assert _cmd_apply_preset_write(
        pg, profile_name=PROFILE, odoo_version=V, description="", shared=True,
        resolved_repos=[{"url": url, "branch": V, "local_path": str(managed)}],
    ) == 0

    (row,) = _store().get_repos_for_profile(PROFILE)
    assert _state(row["id"]) == "present"
    _checkout(pg, row["id"])
    assert (managed / "mine").read_text() == "x"


# --- a checkout the repository has used ----------------------------------------------


def _indexed(repo_id: int) -> None:
    """What a successful index run records."""
    _store().update_repo_status(repo_id, "indexed")


def _run_cloner(pg, repo_id: int) -> clone_ops.CloneOutcome:
    """python -m src.cloner --repo-id N"""
    return clone_ops.ensure_checkout(
        _store().get_repo_by_id(repo_id), profile_name=PROFILE,
        lock=lambda rid: clone_ops.repo_git_lock(pg, rid),
        dir_lock=lambda target: clone_ops.checkout_dir_lock(pg, target),
    )


@pytest.mark.parametrize("status", ["error", "pending", "manual"])
def test_a_used_checkout_survives_whatever_status_its_row_has(pg, tmp_path, status):
    """A failed or killed fetch, or a preset, may have left any status on it. The
    repository's key is revoked meanwhile: nothing could be cloned again."""
    origin = _origin(tmp_path, "a", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(origin))
    checkout = Path(_checkout(pg, rid)["local_path"])
    (checkout / "mine").write_text("x")
    _indexed(rid)
    _store().set_clone_status(rid, status)
    away = origin.origin.rename(tmp_path / "away.git")
    assert _state(rid) == "present"

    row = _checkout(pg, rid)
    assert "does not appear to be a git repo" in pipeline_repo.refresh_before_scan(row, pg)
    assert _run_cloner(pg, rid).outcome == clone_ops.OUTCOME_FAILED
    assert _state(rid) == "present" and (checkout / "mine").exists()

    away.rename(origin.origin)
    assert _run_cloner(pg, rid).outcome == clone_ops.OUTCOME_REFRESHED
    assert _state(rid) == "present" and (checkout / "mine").exists()
    assert _store().get_repo_by_id(rid)["clone_status"] == "cloned"


def test_a_used_checkout_is_not_taken_by_another_repository(pg, tmp_path):
    """The first row's last fetch failed: it still owns its directory."""
    url = _url(_origin(tmp_path, "a", "addons", "viin_ident_x"))
    first_profile = _profile()
    first = _add(first_profile, url)
    _checkout(pg, first)
    _store().update_profile(first_profile, name="ident_renamed")
    _indexed(first)
    _store().set_clone_status(first, "error", error_msg="revoked")
    newcomer = _add(_profile(), url)

    with pytest.raises(RepoCheckoutUnavailable, match=f"id={first}"):
        _checkout(pg, newcomer)

    assert (_state(first), _state(newcomer)) == ("present", "missing")


@pytest.mark.parametrize("edit", ["no such repository", "no such branch"])
def test_a_clone_that_fails_leaves_the_old_directory_and_one_that_works_replaces_it(
    pg, tmp_path, edit,
):
    old = _origin(tmp_path, "a", "addons", "viin_ident_old")
    new = _origin(tmp_path, "b", "addons", "viin_ident_new")
    rid = _add(_profile(), _url(old))
    checkout = Path(_checkout(pg, rid)["local_path"])
    _indexed(rid)
    if edit == "no such branch":
        _store().update_repo(rid, url=_url(new), branch="typo")
    else:
        _store().update_repo(rid, url=f"file://{tmp_path}/nowhere/addons.git")

    for attempt in (lambda: _checkout(pg, rid), lambda: _run_cloner(pg, rid)):
        with contextlib.suppress(RepoCheckoutUnavailable):
            assert not attempt().ok
        assert _state(rid) == "missing", "the old code is not the new repository's"
        assert run_git(checkout, "status", "--porcelain") == ""
        assert run_git(checkout, "config", "remote.origin.url") == _url(old)
        assert list(checkout.parent.iterdir()) == [checkout]

    _store().update_repo(rid, url=_url(old), branch=V)
    assert _state(rid) == "present", "the edit undone, nothing has to be cloned"

    _store().update_repo(rid, url=_url(new))
    _checkout(pg, rid)
    assert _state(rid) == "present" and list(checkout.parent.iterdir()) == [checkout]
    assert (checkout / "viin_ident_new").is_dir() and not (checkout / "viin_ident_old").exists()


# --- a full index after the checkout was switched -------------------------------------


@pytest.mark.neo4j
@pytest.mark.parametrize("between", ["cloner", "failed run", "cloner, edited before the upgrade"])
def test_the_index_after_a_branch_switch_is_full_whoever_switched(
    pg, graph, tmp_path, monkeypatch, between,
):
    """The two branches are one commit, so only the version tells them apart: an
    incremental run would find nothing to write."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_sw")
    run_git(repo.path, "push", "-q", "origin", "HEAD:refs/heads/97.0")
    rid = _add(_profile(), _url(repo), branch="97.0")
    try:
        run(pg, PROFILE)
        assert repo_row(pg, rid)["head_sha"] == repo.head()

        if between == "cloner, edited before the upgrade":
            with pg.cursor() as cur:  # the edit left head_sha as it was
                cur.execute("UPDATE repos SET branch = %s WHERE id = %s", (V, rid))
        else:
            _store().update_repo(rid, branch=V)
        if between == "failed run":
            with monkeypatch.context() as m:
                m.setattr(pipeline_repo, "_parse_and_write", _boom)
                with pytest.raises(Exception, match="stopped after the fetch"):
                    run(pg, PROFILE)
        else:
            assert _run_cloner(pg, rid).ok
        row = _store().get_repo_by_id(rid)
        assert clone_ops.other_branch_on_disk(row) is None, "precondition: switched"
        assert row["head_sha"] is None

        assert not run(pg, PROFILE)["lifecycle"]["errors"]

        assert_live(graph, pg, "viin_ident_sw")
        assert repo_row(pg, rid)["head_sha"] == repo.head()
    finally:
        with graph.session() as session:
            session.run("MATCH (n {odoo_version: '97.0'}) DETACH DELETE n")


def _boom(*_args, **_kwargs):
    raise RuntimeError("stopped after the fetch")


@pytest.mark.neo4j
@pytest.mark.parametrize("workers", [1, 2])
def test_an_edit_during_a_run_is_not_taken_for_indexed(
    pg, graph, tmp_path, monkeypatch, workers,
):
    if workers > 1:
        def connect():
            conn = psycopg2.connect(get_test_dsn())
            conn.autocommit = True
            return conn

        monkeypatch.setattr("src.indexer.pipeline.open_production_pg", connect)
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    dev_head = _branch(repo, f"{V}-dev")
    rid = _add(_profile(), _url(repo))
    monkeypatch.setattr(
        pipeline_repo, "_LIFECYCLE_TEST_BARRIER",
        lambda _repo: _store().update_repo(rid, branch=f"{V}-dev"))

    run(pg, PROFILE, max_workers=workers)

    row = repo_row(pg, rid)
    assert row["head_sha"] is None
    assert row["last_indexed_at"] is None and row["status"] != "indexed"

    monkeypatch.setattr(pipeline_repo, "_LIFECYCLE_TEST_BARRIER", None)
    run(pg, PROFILE)
    row = repo_row(pg, rid)
    assert (row["status"], row["head_sha"]) == ("indexed", dev_head)
    assert row["last_indexed_at"] is not None


@pytest.mark.neo4j
def test_an_edit_during_a_run_that_had_nothing_to_do_is_not_marked_indexed(
    pg, graph, tmp_path, monkeypatch,
):
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    _branch(repo, f"{V}-dev")
    rid = _add(_profile(), _url(repo))
    run(pg, PROFILE)
    before = repo_row(pg, rid)["last_indexed_at"]
    plan = pipeline_repo.plan_repo_run

    def edited_then_planned(*args, **kwargs):
        _store().update_repo(rid, branch=f"{V}-dev")
        result = plan(*args, **kwargs)
        assert result.mode == pipeline_repo.RUN_SKIP, "precondition: nothing to do"
        return result

    monkeypatch.setattr(pipeline_repo, "plan_repo_run", edited_then_planned)
    run(pg, PROFILE)

    row = repo_row(pg, rid)
    assert (row["head_sha"], row["last_indexed_at"]) == (None, before)


# --- a tag called like the branch -------------------------------------------------------


@pytest.mark.neo4j
def test_tags_and_branches_of_the_same_name_change_nothing(pg, graph, tmp_path):
    """git shortens refs/heads/17.0 to heads/17.0 when a tag is called 17.0 too, and
    reads origin/17.0 as a tag or a branch of that name first."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    old = repo.head()
    for ref in (f"refs/tags/{V}", f"refs/tags/origin/{V}", f"refs/tags/heads/{V}"):
        run_git(repo.path, "push", "-q", "origin", f"{old}:{ref}")
    rid = _add(_profile(), _url(repo))
    assert not run(pg, PROFILE)["lifecycle"]["needs_attention"]
    checkout = Path(repo_row(pg, rid)["local_path"])
    assert run_git(checkout, "symbolic-ref", "--short", "HEAD") == f"heads/{V}", "precondition"
    run_git(checkout, "branch", f"origin/{V}", old)

    write_module(repo, "viin_ident_later")
    new = repo.commit("later")
    lifecycle = run(pg, PROFILE)["lifecycle"]

    assert not lifecycle["needs_attention"], lifecycle
    row = _store().get_repo_by_id(rid)
    assert (_state(rid), row["head_sha"]) == ("present", new)
    assert run_git(checkout, "rev-parse", "HEAD") == new
    assert_live(graph, pg, "viin_ident_later")

    # nothing changed: the next fetch keeps what was indexed
    assert pipeline_repo.refresh_before_scan(row, pg) is None
    assert repo_row(pg, rid)["head_sha"] == new


def test_an_edit_to_a_branch_that_shares_its_name_with_a_tag(pg, tmp_path):
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    dev = _branch(repo, f"{V}-dev", "viin_ident_dev")
    run_git(repo.path, "push", "-q", "origin", f"HEAD:refs/tags/{V}-dev")
    rid = _add(_profile(), _url(repo))
    _checkout(pg, rid)

    _store().update_repo(rid, branch=f"{V}-dev")
    row = _store().get_repo_by_id(rid)

    assert pipeline_repo.refresh_before_scan(row, pg) is None
    assert run_git(Path(row["local_path"]), "rev-parse", "HEAD") == dev
    assert clone_ops.other_branch_on_disk(row) is None


# --- the directory a repository had before ----------------------------------------------


def _moved(pg, tmp_path) -> tuple[int, Path]:
    """A cloned repository whose URL was edited to one of another name."""
    rid = _add(_profile(), _url(_origin(tmp_path, "a", "addons", "viin_ident_old")))
    old = Path(_checkout(pg, rid)["local_path"])
    _store().update_repo(rid, url=_url(_origin(tmp_path, "b", "extras", "viin_ident_new")))
    return rid, old


def test_the_old_directory_goes_only_after_the_new_clone_is_in_place(pg, tmp_path):
    rid, old = _moved(pg, tmp_path)
    url = _store().get_repo_by_id(rid)["url"]
    _store().update_repo(rid, url=f"file://{tmp_path}/nowhere/extras.git")
    with pytest.raises(RepoCheckoutUnavailable):
        _checkout(pg, rid)
    assert (old / "viin_ident_old").is_dir(), "nothing took its place yet"

    _store().update_repo(rid, url=url)
    new = Path(_checkout(pg, rid)["local_path"])

    assert new != old and (new / "viin_ident_new").is_dir()
    assert list(old.parent.iterdir()) == [new]


@pytest.mark.parametrize("why", [
    "another row records it", "registered by path", "behind a symlink",
    "another clone uses it", "cannot be removed",
])
def test_an_old_directory_that_is_not_the_repositorys_to_remove_stays(
    pg, tmp_path, monkeypatch, caplog, why,
):
    rid, old = _moved(pg, tmp_path)
    keep, held = old, contextlib.nullcontext()
    if why == "another row records it":
        _store().add_repo(
            _profile("ident_other"), "file:///x/addons.git", V, str(old), clone_status="cloned")
    elif why == "registered by path":
        keep = tmp_path / "operator"
        shutil.move(old, keep)
        _store().update_repo_local_path(rid, str(keep))
    elif why == "behind a symlink":
        keep = tmp_path / "disk"
        shutil.move(old, keep)
        old.symlink_to(keep)
    elif why == "another clone uses it":
        conn = psycopg2.connect(get_test_dsn())
        conn.autocommit = True
        held = clone_ops.checkout_dir_lock(conn, old)
    else:
        real = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            if Path(path) == old:
                raise PermissionError(f"cannot remove {path}")
            return real(path, *args, **kwargs)

        monkeypatch.setattr(clone_ops.shutil, "rmtree", rmtree)

    with held:
        outcome = _run_cloner(pg, rid)

    assert outcome.outcome == clone_ops.OUTCOME_CLONED, "it is no failure of the clone"
    assert _state(rid) == "present"
    assert (keep / "viin_ident_old" / "__manifest__.py").is_file()
    if why in ("another clone uses it", "cannot be removed"):
        assert str(old) in caplog.text


def test_cloning_a_vanished_checkout_again_asks_for_no_full_index(pg, tmp_path):
    """Lost clones are made again on a new disk: what was indexed is what they hold."""
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(repo))
    checkout = Path(_checkout(pg, rid)["local_path"])
    _store().update_repo_head_sha(rid, repo.head())
    shutil.rmtree(checkout)

    assert _run_cloner(pg, rid).outcome == clone_ops.OUTCOME_CLONED

    assert repo_row(pg, rid)["head_sha"] == repo.head()


@pytest.mark.parametrize("case", ["vanished, branch edited", "url edited before the upgrade"])
def test_a_clone_of_something_else_asks_for_a_full_index(pg, tmp_path, case):
    old = _origin(tmp_path, "a", "addons", "viin_ident_x")
    _branch(old, f"{V}-dev")
    rid = _add(_profile(), _url(old))
    checkout = Path(_checkout(pg, rid)["local_path"])
    _store().update_repo_head_sha(rid, old.head())
    if case == "vanished, branch edited":
        shutil.rmtree(checkout)
        _store().update_repo(rid, branch=f"{V}-dev")
    else:
        url = _url(_origin(tmp_path, "b", "addons", "viin_ident_y"))
        with pg.cursor() as cur:  # the edit left head_sha as it was
            cur.execute("UPDATE repos SET url = %s WHERE id = %s", (url, rid))

    assert _run_cloner(pg, rid).outcome == clone_ops.OUTCOME_CLONED

    assert repo_row(pg, rid)["head_sha"] is None


# --- a clone in progress --------------------------------------------------------------


@pytest.fixture
def slow_checkout(tmp_path, monkeypatch):
    """git stops while it writes the files of a clone until ``release`` exists."""
    release = tmp_path / "release"
    config = tmp_path / "gitconfig"
    config.write_text(
        '[filter "slow"]\n'
        f'\tsmudge = "sh -c \'while [ ! -e {release} ]; do sleep 0.05; done; cat\'"\n'
        '\tclean = cat\n'
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    yield release
    release.touch()


def _slow_origin(tmp_path: Path) -> GitRepo:
    repo = GitRepo(tmp_path / "a", "addons")
    write_module(repo, "aa_first")
    write_module(repo, "zz_slow")
    (repo.path / ".gitattributes").write_text("zz_slow/__manifest__.py filter=slow\n")
    repo.commit("add")
    return repo


def _wait_for(condition, what: str) -> None:
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, what
        time.sleep(0.05)


def _half_written() -> Path:
    """The directory of the clone git has stopped in."""
    from src.git_utils import clones_base_dir

    found: list[Path] = []

    def look():
        found[:] = [
            p.parents[1] for p in clones_base_dir().glob("*/*/aa_first/__manifest__.py")
            if not (p.parents[1] / "zz_slow" / "__manifest__.py").exists()
        ]
        return found

    _wait_for(look, "no file was written")
    return found[0]


@contextlib.contextmanager
def _clone_running(repo_id: int, release: Path):
    """The cloner of *repo_id*, stopped with half of the files written; yields
    the directory it is writing."""
    outcomes = []

    def clone():
        with _session() as conn:
            row = _store().get_repo_by_id(repo_id)
            outcomes.append(clone_ops.ensure_checkout(
                row, profile_name=row["profile_name"],
                lock=lambda rid: clone_ops.repo_git_lock(conn, rid),
                dir_lock=lambda target: clone_ops.checkout_dir_lock(conn, target),
            ))

    thread = threading.Thread(target=clone)
    thread.start()
    try:
        yield _half_written()
    finally:
        release.touch()
        thread.join(30)
    assert [o.outcome for o in outcomes] == ["cloned"], outcomes


def _assert_no_reader_finds_a_checkout(pg, repo_id: int) -> None:
    from src.indexer.lifecycle_audit import _audit_repo
    from src.web_ui.routes.admin_lifecycle import _repo_view

    row = _store().get_repo_by_id(repo_id)
    assert clone_ops.checkout_state(row) == "missing"
    assert _repo_view(row)["checkout_on_disk"] is False
    entry, _head = _audit_repo(row, conn=pg, store=None, writer=None)
    assert entry["next_run"] == "not_cloned"
    with pytest.raises(RepoCheckoutUnavailable, match="--no-fetch"):
        _checkout(pg, repo_id, refresh=False)


def test_a_clone_in_progress_is_no_checkout_for_any_reader(pg, tmp_path, slow_checkout):
    rid = _add(_profile(), _url(_slow_origin(tmp_path)))
    registered = Path(_store().get_repo_by_id(rid)["local_path"])
    with _clone_running(rid, slow_checkout) as half:
        assert run_git(half, "rev-parse", "HEAD"), "it looks finished: a commit, and files"
        assert not registered.exists()
        assert _state(rid) == "cloning"
        _assert_no_reader_finds_a_checkout(pg, rid)

    assert _state(rid) == "present" and not half.exists()


def test_the_old_checkout_stays_whole_while_the_new_url_is_cloned(pg, tmp_path, slow_checkout):
    old = _origin(tmp_path, "old", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(old))
    checkout = Path(_checkout(pg, rid)["local_path"])
    _indexed(rid)
    _store().update_repo(rid, url=_url(_slow_origin(tmp_path)))

    with _clone_running(rid, slow_checkout):
        assert run_git(checkout, "status", "--porcelain") == ""
        assert (checkout / "viin_ident_x" / "__manifest__.py").is_file()
        _assert_no_reader_finds_a_checkout(pg, rid)

    assert _state(rid) == "present"
    assert (checkout / "zz_slow" / "__manifest__.py").is_file()
    assert not (checkout / "viin_ident_x").exists()


def test_what_a_killed_clone_leaves_is_no_repository_and_goes_with_the_next(
    pg, tmp_path, slow_checkout,
):
    old = _origin(tmp_path, "old", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(old))
    checkout = Path(_checkout(pg, rid)["local_path"])
    _indexed(rid)
    _store().update_repo(rid, url=_url(_slow_origin(tmp_path)))
    cloner = subprocess.Popen(
        [sys.executable, "-c", _CLONER, get_test_dsn(), str(rid)],
        cwd=Path(__file__).resolve().parents[1], start_new_session=True,
    )
    try:
        left = _half_written()
    finally:
        os.killpg(cloner.pid, signal.SIGKILL)
        cloner.wait()
    slow_checkout.touch()

    assert left.is_dir() and sorted(checkout.parent.iterdir()) == sorted([checkout, left])
    assert (checkout / "viin_ident_x" / "__manifest__.py").is_file(), "the old one is whole"
    _assert_no_reader_finds_a_checkout(pg, rid)
    for url in (f"https://h/o/{left.name}", f"git@h:o/{left.name}.git", f"git@h:{left.name}"):
        assert default_clone_dir(PROFILE, url) != left, "no repository can be called that"

    _wait_for(lambda: not _busy(rid), "the killed cloner's session still holds the lock")
    _checkout(pg, rid)

    assert list(checkout.parent.iterdir()) == [checkout]
    assert (checkout / "zz_slow" / "__manifest__.py").is_file() and _state(rid) == "present"


def test_a_leftover_goes_even_when_the_repository_needs_no_clone_any_more(pg, tmp_path):
    url = _url(_origin(tmp_path, "a", "addons", "viin_ident_x"))
    rid = _add(_profile(), url)
    checkout = Path(_checkout(pg, rid)["local_path"])
    _indexed(rid)
    left = checkout.with_name(clone_ops._CLONING.format(rid))
    (left / ".git").mkdir(parents=True)

    assert pipeline_repo.refresh_before_scan(_store().get_repo_by_id(rid), pg) is None

    assert list(checkout.parent.iterdir()) == [checkout]


# python -m src.cloner --repo-id N, with the hosts setting of these tests.
_CLONER = """
import sys
from src import settings
from src.cloner.__main__ import main
from src.db.pg import init_pool
settings._cache[("indexer.git_allowed_hosts", None)] = (["localhost"], float("inf"))
init_pool(sys.argv[1], min_conn=1, max_conn=3)
sys.exit(main(["--repo-id", sys.argv[2]]))
"""


def _busy(repo_id: int) -> bool:
    from src.web_ui.helpers.index_runs import repos_in_git_operation

    return bool(repos_in_git_operation([{"id": repo_id}]))


def test_the_reconcile_reads_no_module_from_a_clone_in_progress(pg, tmp_path, slow_checkout):
    """Its git index is not written yet: it would say the repository ships nothing."""
    from src.db.module_presence import ModulePresenceStore
    from src.db.pg import get_pool
    from src.indexer.reconcile import _head_shipped_names

    rid = _add(_profile(), _url(_slow_origin(tmp_path)))

    def names():
        (row,) = ModulePresenceStore(get_pool()).repo_sync_state(V)
        return _head_shipped_names(row, V)

    with _clone_running(rid, slow_checkout):
        assert names() is None, "nothing can be proven from it"
    assert names() == {"aa_first", "zz_slow"}


@pytest.mark.neo4j
def test_a_run_that_meets_a_running_clone_waits_and_indexes_all_of_it(
    pg, graph, tmp_path, slow_checkout, monkeypatch,
):
    rid = _add(_profile(), _url(_slow_origin(tmp_path)))
    results: list[dict] = []
    # The run asks how long it may wait just before it asks for the lock.
    at_the_lock = threading.Event()
    how_long = pipeline_repo._git_lock_wait_seconds
    monkeypatch.setattr(
        pipeline_repo, "_git_lock_wait_seconds", lambda: (at_the_lock.set(), how_long())[1])

    def index():
        with _session() as conn:
            results.append(run(conn, PROFILE))

    checkout = Path(_store().get_repo_by_id(rid)["local_path"])
    with _clone_running(rid, slow_checkout) as half:
        clone = (half / ".git").stat().st_ino
        indexer = threading.Thread(target=index)
        indexer.start()
        assert at_the_lock.wait(120), "the run never came to the repository"
        time.sleep(2)
        assert indexer.is_alive() and not results, "the run waits for the clone"
    indexer.join(120)

    (summary,) = results
    assert not summary["lifecycle"]["needs_attention"], summary["lifecycle"]
    assert (checkout / ".git").stat().st_ino == clone, "indexed as it is, not cloned again"
    assert_live(graph, pg, "aa_first")
    assert_live(graph, pg, "zz_slow")


@pytest.mark.neo4j
@pytest.mark.parametrize("cloned_before", [False, True])
def test_a_git_operation_that_outlasts_the_wait_leaves_the_run_needing_attention(
    pg, graph, tmp_path, monkeypatch, cloned_before,
):
    repo = _origin(tmp_path, "a", "addons", "viin_ident_x")
    rid = _add(_profile(), _url(repo))
    if cloned_before:
        _checkout(pg, rid)
    monkeypatch.setattr(pipeline_repo, "_git_lock_wait_seconds", lambda: 1)

    with _another_git_operation(rid):
        lifecycle = run(pg, PROFILE)["lifecycle"]

    assert lifecycle["needs_attention"]
    (line,) = lifecycle["unavailable_repos"]
    assert line.startswith(f"repo id={rid} ") and "still running after 1 seconds" in line
    row = repo_row(pg, rid)
    assert row["head_sha"] is None and row["status"] == "error"
    assert module_node(graph, "viin_ident_x") is None

    assert not run(pg, PROFILE)["lifecycle"]["needs_attention"]
    assert_live(graph, pg, "viin_ident_x")


def test_the_wait_is_as_long_as_one_git_command_may_run(pg):
    with pg.cursor() as cur:
        cur.execute(
            "INSERT INTO app_settings "
            "(key, value_json, default_value, category, scope, data_type) "
            "VALUES ('indexer.git_clone_timeout_seconds', '{\"v\": 777}', '{}', 'indexer', "
            "'system', 'duration_seconds')",
        )
    assert pipeline_repo._git_lock_wait_seconds() == 777
