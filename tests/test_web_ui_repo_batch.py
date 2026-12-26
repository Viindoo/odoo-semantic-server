# SPDX-License-Identifier: AGPL-3.0-or-later
"""Registering repositories through the Web API (one or several at once), and
indexing a profile without picking one of its repositories (#410). Business
rules protected:

* A batch adds every valid row; a duplicate or invalid row is reported and does
  not stop the others. Results keep the request order.
* A repository is (url, branch) within a profile: registered twice, it is a
  duplicate (409 on the single add), never a server error.
* The batch follows the single add's rules: tenant write scope, the SSH key is
  an admin choice and server-resolved for everyone else.
* Every Web registration (add, batch add, edit) takes only a remote git URL the
  server can clone safely; anything else is refused and nothing is stored.
* ... and only one on a host of the setting ``indexer.git_allowed_hosts``: the
  server must not be made to talk to its own network. An admin's edit of the
  setting takes effect at once.
* A request that has to wait for a profile (it is being deleted, which takes as
  long as removing its modules) leaves the server free for every other request.
* A profile holds one repository per clone directory.
* The batch starts no clone (the next index run clones its rows, so they do not
  race it for the git locks) and does its work off the event loop; the single
  add still clones an SSH url at once.
* An SSH key that does not exist refuses the request and stores nothing.
* Indexing a profile behaves like indexing one of its repositories: one job,
  "already running" when the run in progress covers all its repositories, 409
  when it does not; a profile without repositories of its own is refused.
* No Web UI index start while a clone of one of the profile's repositories is
  really running (its git lock is held); a clone that died blocks nothing.
* The listing says what each checkout is (present, missing, unavailable,
  cloning) from the row, the disk and the locks, and clone-all clones exactly the missing ones -
  never a checkout that is there or one registered by path.
"""
from __future__ import annotations

import asyncio
import os
import threading
import unittest.mock as mock
from contextlib import contextmanager

import httpx
import psycopg2
import pytest

from src.db.migrate import run_migrations
from src.web_ui.app import create_app
from src.web_ui.auth import hash_password
from tests._profile_lock import profile_lock_session
from tests.conftest import get_test_dsn

pytestmark = pytest.mark.postgres

os.environ.setdefault("WEBUI_SESSION_SECRET", "test-secret-repo-batch-add-32-bytes!!")

PASSWORD = "Pass-1234567890!"
HTTPS_A = "https://example.invalid/org/alpha.git"
HTTPS_B = "https://example.invalid/org/beta.git"
HTTPS_C = "https://example.invalid/org/gamma.git"
SSH_A = "git@example.invalid:org/delta.git"
SSH_B = "ssh://git@example.invalid/org/epsilon.git"


@pytest.fixture(autouse=True)
def _real_auth(monkeypatch):
    monkeypatch.delenv("WEBUI_AUTH_DISABLED", raising=False)


@pytest.fixture
def popen():
    """No process is started: the cloner and the indexer are recorded only."""
    with mock.patch("subprocess.Popen") as spawned:
        yield spawned


def _user(conn, username: str, *, admin: bool) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO webui_users (username, password_hash, email, email_verified, "
            "is_admin, is_active) VALUES (%s, %s, %s, TRUE, %s, TRUE) RETURNING id",
            (username, hash_password(PASSWORD), f"{username}@test.invalid", admin),
        )
        return cur.fetchone()[0]


def _tenant(conn, name: str, member_id: int | None = None) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO tenants (name) VALUES (%s) RETURNING id", (name,))
        tid = cur.fetchone()[0]
        if member_id is not None:
            cur.execute("INSERT INTO tenant_members (user_id, tenant_id, role) "
                        "VALUES (%s, %s, 'member')", (member_id, tid))
    return tid


@pytest.fixture
def world(clean_pg, allow_git_hosts):
    """Migrated database with an admin, a member of tenant ``t1``, and ``t2``;
    OSM clones from ``example.invalid``."""
    run_migrations(clean_pg)
    allow_git_hosts("example.invalid")
    _user(clean_pg, "rb_admin", admin=True)
    member = _user(clean_pg, "rb_member", admin=False)
    return {
        "pg": clean_pg,
        "t1": _tenant(clean_pg, "rb_t1", member),
        "t2": _tenant(clean_pg, "rb_t2"),
    }


def _client(app, cookies=None):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                             base_url="http://127.0.0.1", cookies=cookies)


async def _as(username: str) -> httpx.AsyncClient:
    app = create_app()
    async with _client(app) as c:
        resp = await c.post("/api/auth/login",
                            json={"username": username, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return _client(app, dict(resp.cookies))


def _profile(name: str, tenant_id: int | None = None, parent_id: int | None = None) -> int:
    from src.db.pg import repo_store

    visibility = {"shared": True} if tenant_id is None else {"tenant_id": tenant_id}
    return repo_store().add_profile(
        name=name, odoo_version="17.0", parent_id=parent_id, **visibility,
    )


def _key(name: str) -> int:
    from src.db.pg import auth_store

    return auth_store().save_ssh_key(name, "ssh-ed25519 AAAA" + name, "encrypted-" + name)


def _stored(profile_id: int) -> list[dict]:
    from src.db.pg import repo_store

    return repo_store().get_repos_for_profile_by_id(profile_id)


def _cloned_ids(popen) -> list[int]:
    return [
        int(call.args[0][call.args[0].index("--repo-id") + 1])
        for call in popen.call_args_list
        if "src.cloner" in call.args[0]
    ]


def _audit_rows(conn, action: str) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT target, success, detail FROM admin_audit_log WHERE action = %s "
            "ORDER BY id", (action,),
        )
        return cur.fetchall()


def _job_count(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM indexer_jobs")
        return cur.fetchone()[0]


# --- batch add ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_batch_adds_every_row_and_a_rows_branch_wins_over_the_requests(world, popen):
    from src.git_utils import default_clone_dir

    pid = _profile("rb_shop")
    async with await _as("rb_admin") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0",
            "repos": [
                {"url": f"  {HTTPS_A} "},
                {"url": HTTPS_B, "branch": "16.0"},
                {"url": HTTPS_C, "branch": None},
            ],
        })

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["ok"], body["profile_id"], body["added"], body["skipped"]) == (True, pid, 3, 0)
    stored = _stored(pid)
    assert [(r["url"], r["branch"]) for r in stored] == [
        (HTTPS_A, "17.0"), (HTTPS_B, "16.0"), (HTTPS_C, "17.0")]
    assert body["results"] == [
        {"url": r["url"], "branch": r["branch"], "status": "added", "repo_id": r["id"],
         "clone_status": "manual", "error": None}
        for r in stored
    ]
    assert [r["local_path"] for r in stored] == [
        str(default_clone_dir("rb_shop", url)) for url in (HTTPS_A, HTTPS_B, HTTPS_C)]
    popen.assert_not_called()
    ((target, success, detail),) = _audit_rows(world["pg"], "repo.create")
    assert (target, success) == (str(pid), True)
    assert detail["added"] == 3 and detail["repo_ids"] == [r["id"] for r in stored]


@pytest.mark.asyncio
async def test_duplicate_and_invalid_rows_are_reported_and_the_rest_are_added(world, popen):
    pid = _profile("rb_mixed")
    async with await _as("rb_admin") as c:
        first = await c.post("/api/repos/repos", json={
            "profile": "rb_mixed", "url": HTTPS_A, "branch": "17.0"})
        assert first.status_code == 200, first.text
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "repos": [
                {"url": HTTPS_A, "branch": "17.0"},   # already in the profile
                {"url": "   ", "branch": "17.0"},     # no url
                {"url": HTTPS_B, "branch": "  "},     # no branch anywhere
                {"url": HTTPS_A, "branch": "16.0"},   # same checkout, another branch
                {"url": "http://[broken", "branch": "17.0"},
                {"url": HTTPS_C, "branch": "17.0"},
            ],
        })

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [r["status"] for r in body["results"]] == [
        "duplicate", "invalid", "invalid", "invalid", "invalid", "added"]
    assert (body["added"], body["skipped"]) == (1, 5)
    for row in body["results"]:
        if row["status"] != "added":
            assert row["repo_id"] is None and row["clone_status"] is None and row["error"]
    assert [(r["url"], r["branch"]) for r in _stored(pid)] == [
        (HTTPS_A, "17.0"), (HTTPS_C, "17.0")]


@pytest.mark.asyncio
async def test_a_row_repeated_in_the_request_is_a_duplicate(world, popen):
    pid = _profile("rb_repeat")
    async with await _as("rb_admin") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0",
            "repos": [
                {"url": HTTPS_A},
                {"url": f"{HTTPS_A} ", "branch": "17.0"},
                {"url": SSH_A},   # no key selected: refused
                {"url": SSH_A},   # and still a repeat
            ],
        })

    assert [r["status"] for r in resp.json()["results"]] == [
        "added", "duplicate", "invalid", "duplicate"]
    assert len(_stored(pid)) == 1


@pytest.mark.asyncio
async def test_a_batch_stores_the_ssh_rows_with_the_chosen_key_and_starts_no_clone(
    world, popen,
):
    pid = _profile("rb_ssh")
    _key("rb-first")
    chosen = _key("rb-chosen")
    async with await _as("rb_admin") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "ssh_key_id": str(chosen),
            "repos": [{"url": SSH_A}, {"url": HTTPS_A}, {"url": SSH_B}],
        })

    body = resp.json()
    assert [(r["status"], r["clone_status"], r["error"]) for r in body["results"]] == [
        ("added", "manual", None)] * 3
    stored = _stored(pid)
    assert [r["ssh_key_id"] for r in stored] == [chosen, None, chosen]
    assert [r["clone_status"] for r in stored] == ["manual"] * 3
    popen.assert_not_called()


@pytest.mark.asyncio
async def test_the_single_add_clones_an_ssh_url_at_once_and_no_other(world, popen):
    pid = _profile("rb_single")
    key = _key("rb-single")
    async with await _as("rb_admin") as c:
        ssh = await c.post("/api/repos/repos", json={
            "profile": "rb_single", "url": SSH_A, "branch": "17.0",
            "ssh_key_id": str(key)})
        https = await c.post("/api/repos/repos", json={
            "profile": "rb_single", "url": HTTPS_A, "branch": "17.0"})

    ssh_id, https_id = [r["id"] for r in _stored(pid)]
    assert ssh.json() == {"ok": True, "repo_id": ssh_id, "clone_status": "pending"}
    assert https.json() == {"ok": True, "repo_id": https_id}
    assert _cloned_ids(popen) == [ssh_id]


@pytest.mark.asyncio
async def test_the_next_index_run_clones_what_a_batch_added(
    world, popen, tmp_path, monkeypatch,
):
    from src.indexer import pipeline_repo

    monkeypatch.setenv("HOME", str(tmp_path))  # the clones folder
    pid = _profile("rb_run")
    key = _key("rb-run")
    async with await _as("rb_admin") as c:
        await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "ssh_key_id": str(key), "repos": [{"url": HTTPS_A}]})
    (row,) = _stored(pid)
    assert not os.path.isdir(row["local_path"])

    def made(_url, _branch, target_dir, **_kwargs):
        target_dir.mkdir(parents=True)

    with mock.patch("src.clone_ops.clone_repo", side_effect=made) as clone:
        pipeline_repo._ensure_repo_checkout(
            dict(row), world["pg"], refresh=True, profile_name="rb_run")

    assert clone.call_args.args[0] == HTTPS_A
    assert os.path.isdir(row["local_path"])
    (stored,) = _stored(pid)
    assert (stored["local_path"], stored["clone_status"]) == (row["local_path"], "cloned")


@pytest.mark.asyncio
async def test_a_batch_does_its_work_off_the_event_loop(world, popen):
    from src.db.pg import repo_store

    pid = _profile("rb_loop")
    real_add = type(repo_store()).add_repo
    on_loop: list[bool] = []

    def add_repo(self, **kwargs):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real_add(self, **kwargs)

    async with await _as("rb_admin") as c:
        with mock.patch.object(type(repo_store()), "add_repo", add_repo):
            resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
                "branch": "17.0", "repos": [{"url": HTTPS_A}, {"url": HTTPS_B}]})

    assert resp.json()["added"] == 2
    assert on_loop == [False, False]


@pytest.mark.asyncio
async def test_an_admin_without_a_key_gets_the_ssh_rows_refused_only(world, popen):
    pid = _profile("rb_nokey")
    _key("rb-unused")
    async with await _as("rb_admin") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "repos": [{"url": SSH_A}, {"url": HTTPS_A}],
        })

    ssh_row, https_row = resp.json()["results"]
    assert ssh_row["status"] == "invalid" and "SSH key" in ssh_row["error"]
    assert https_row["status"] == "added"
    assert [r["url"] for r in _stored(pid)] == [HTTPS_A]
    popen.assert_not_called()


@pytest.mark.asyncio
async def test_a_members_batch_uses_the_shared_key_whatever_the_request_names(world, popen):
    pid = _profile("rb_member_ssh", tenant_id=world["t1"])
    shared = _key("rb-shared")
    decoy = _key("rb-decoy")
    async with await _as("rb_member") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "ssh_key_id": str(decoy), "repos": [{"url": SSH_A}],
        })

    assert resp.json()["added"] == 1, resp.text
    (repo,) = _stored(pid)
    assert repo["ssh_key_id"] == shared and repo["tenant_id"] == world["t1"]


@pytest.mark.asyncio
async def test_a_member_without_a_shared_key_gets_the_ssh_rows_refused_only(world, popen):
    pid = _profile("rb_member_nokey", tenant_id=world["t1"])
    async with await _as("rb_member") as c:
        resp = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "ssh_key_id": "1",
            "repos": [{"url": SSH_A}, {"url": HTTPS_A}],
        })

    ssh_row, https_row = resp.json()["results"]
    assert ssh_row["status"] == "invalid" and "shared SSH key" in ssh_row["error"]
    assert https_row["status"] == "added"
    assert [r["url"] for r in _stored(pid)] == [HTTPS_A]


@pytest.mark.asyncio
@pytest.mark.parametrize("key_id", ["987654", "99999999999999999999"])
async def test_an_unknown_ssh_key_refuses_both_adds_and_stores_nothing(world, popen, key_id):
    pid = _profile("rb_badkey")
    async with await _as("rb_admin") as c:
        single = await c.post("/api/repos/repos", json={
            "profile": "rb_badkey", "url": SSH_A, "branch": "17.0", "ssh_key_id": key_id})
        batch = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "ssh_key_id": key_id,
            "repos": [{"url": HTTPS_A}, {"url": SSH_A}],
        })

    for resp in (single, batch):
        assert resp.status_code == 400, resp.text
        assert f"SSH key {key_id} does not exist" in resp.json()["error"]
    assert _stored(pid) == []
    popen.assert_not_called()


@pytest.mark.asyncio
async def test_a_member_cannot_batch_add_outside_their_tenant(world, popen):
    theirs = _profile("rb_t2_profile", tenant_id=world["t2"])
    shared = _profile("rb_shared_profile")
    async with await _as("rb_member") as c:
        answers = [
            await c.post(f"/api/repos/profiles/{pid}/repos",
                         json={"branch": "17.0", "repos": [{"url": HTTPS_A}]})
            for pid in (theirs, shared)
        ]

    assert [a.status_code for a in answers] == [403, 403]
    assert _stored(theirs) == [] and _stored(shared) == []


@pytest.mark.asyncio
async def test_a_batch_is_refused_as_a_whole_for_an_unknown_profile_or_row_count(world, popen):
    pid = _profile("rb_limits")
    rows = [{"url": f"https://example.invalid/r{i}.git"} for i in range(51)]
    async with await _as("rb_admin") as c:
        missing = await c.post("/api/repos/profiles/999999/repos",
                               json={"branch": "17.0", "repos": rows[:1]})
        none = await c.post(f"/api/repos/profiles/{pid}/repos",
                            json={"branch": "17.0", "repos": []})
        too_many = await c.post(f"/api/repos/profiles/{pid}/repos",
                                json={"branch": "17.0", "repos": rows})
        no_url = await c.post(f"/api/repos/profiles/{pid}/repos",
                              json={"branch": "17.0", "repos": [{"branch": "17.0"}]})
        assert _stored(pid) == []
        full = await c.post(f"/api/repos/profiles/{pid}/repos",
                            json={"branch": "17.0", "repos": rows[:50]})

    assert missing.status_code == 404
    assert [r.status_code for r in (none, too_many, no_url)] == [422, 422, 422]
    assert full.status_code == 200 and full.json()["added"] == 50


@pytest.mark.asyncio
async def test_a_single_add_whose_clone_cannot_start_says_the_repo_was_added(world):
    pid = _profile("rb_spawn")
    key = _key("rb-spawn")
    async with await _as("rb_admin") as c:
        with mock.patch("subprocess.Popen", side_effect=OSError("Cannot allocate memory")):
            resp = await c.post("/api/repos/repos", json={
                "profile": "rb_spawn", "url": SSH_A, "branch": "17.0",
                "ssh_key_id": str(key)})

    (repo,) = _stored(pid)
    assert resp.status_code == 500
    assert resp.json()["ok"] is False and resp.json()["repo_id"] == repo["id"]
    assert "clone could not be started" in resp.json()["error"]


@pytest.mark.asyncio
async def test_a_row_that_fails_unexpectedly_hides_the_driver_text(world, popen):
    from src.db.pg import repo_store

    pid = _profile("rb_boom")
    real_add = type(repo_store()).add_repo

    def add_repo(self, **kwargs):
        if kwargs["url"] == HTTPS_A:
            raise RuntimeError("relation repos_secret does not exist")
        return real_add(self, **kwargs)

    async with await _as("rb_admin") as c:
        with mock.patch.object(type(repo_store()), "add_repo", add_repo):
            batch = await c.post(f"/api/repos/profiles/{pid}/repos", json={
                "branch": "17.0", "repos": [{"url": HTTPS_A}, {"url": HTTPS_B}]})
            single = await c.post("/api/repos/repos", json={
                "profile": "rb_boom", "url": HTTPS_A, "branch": "17.0"})

    assert [r["status"] for r in batch.json()["results"]] == ["error", "added"]
    assert single.status_code == 500
    assert "repos_secret" not in batch.text + single.text


# --- single add --------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [HTTPS_A, SSH_A])
async def test_adding_a_registered_repository_again_is_a_conflict(world, popen, url):
    pid = _profile("rb_twice")
    key = _key("rb-twice")
    payload = {"profile": "rb_twice", "url": url, "branch": "17.0", "ssh_key_id": str(key)}
    async with await _as("rb_admin") as c:
        first = await c.post("/api/repos/repos", json=payload)
        again = await c.post("/api/repos/repos", json=payload)

    assert first.status_code == 200, first.text
    (repo,) = _stored(pid)
    assert first.json()["repo_id"] == repo["id"]
    assert again.status_code == 409, again.text
    assert "already registered" in again.json()["error"]
    assert "constraint" not in again.text


@pytest.mark.asyncio
@pytest.mark.parametrize("url,branch", [("   ", "17.0"), ("", "17.0"), (HTTPS_A, "  ")])
async def test_the_single_add_refuses_an_empty_url_or_branch(world, popen, url, branch):
    pid = _profile("rb_empty")
    async with await _as("rb_admin") as c:
        resp = await c.post("/api/repos/repos", json={
            "profile": "rb_empty", "url": url, "branch": branch})

    assert resp.status_code == 400, resp.text
    assert "required" in resp.json()["error"]
    assert _stored(pid) == []


# --- which URLs the Web API registers -----------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "file:///srv/other-tenant", "/srv/other-tenant", "--upload-pack=touch/x",
    "https://example.invalid/org/..",
])
async def test_an_unsafe_url_is_refused_by_every_web_registration(world, popen, url):
    pid = _profile("rb_unsafe")
    async with await _as("rb_admin") as c:
        batch = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "repos": [{"url": url}, {"url": HTTPS_A}]})
        single = await c.post("/api/repos/repos", json={
            "profile": "rb_unsafe", "url": url, "branch": "17.0"})
        (kept,) = _stored(pid)
        edited = await c.patch(f"/api/repos/repos/{kept['id']}", json={"url": url})

    refused, added = batch.json()["results"]
    assert refused["status"] == "invalid" and "\n" not in refused["error"]
    assert added["status"] == "added"
    for resp in (single, edited):
        assert resp.status_code == 400, resp.text
        assert resp.json()["error"] == refused["error"]
    assert [r["url"] for r in _stored(pid)] == [HTTPS_A]
    popen.assert_not_called()


SETTING = "indexer.git_allowed_hosts"


@pytest.mark.asyncio
@pytest.mark.parametrize("host", [
    "127.0.0.1:8003", "localhost", "[::1]", "169.254.169.254", "10.0.0.5", "git.corp",
    "github.com.example.net",
])
@pytest.mark.parametrize("url", [
    "http://{}/org/addons.git", "https://{}/org/addons.git", "ssh://git@{}/org/addons.git",
])
async def test_a_member_cannot_make_the_server_clone_from_another_host(
    world, popen, allow_git_hosts, host, url,
):
    url, member = url.format(host), "rb_member"
    allow_git_hosts("github.com")
    _key("shared")
    pid = _profile("rb_hosts", tenant_id=world["t1"])
    good = "https://github.com/org/addons.git"
    async with await _as(member) as c:
        single = await c.post("/api/repos/repos", json={
            "profile": "rb_hosts", "url": url, "branch": "17.0"})
        batch = await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "repos": [{"url": url}, {"url": good}]})
        (kept,) = _stored(pid)
        edited = await c.patch(f"/api/repos/repos/{kept['id']}", json={"url": url})

    refused, added = batch.json()["results"]
    assert (refused["status"], added["status"]) == ("invalid", "added")
    assert SETTING in refused["error"] and "\n" not in refused["error"]
    for resp in (single, edited):
        assert resp.status_code == 400, resp.text
        assert resp.json()["error"] == refused["error"]
    assert [r["url"] for r in _stored(pid)] == [good]
    popen.assert_not_called()


@pytest.mark.asyncio
async def test_an_admin_opens_and_closes_a_host_with_the_setting(world, popen, monkeypatch):
    from src.settings import invalidate_all

    invalidate_all()  # no row: the default hosts
    _profile("rb_setting")
    with monkeypatch.context() as m:
        m.setenv("WEBUI_AUTH_DISABLED", "1")  # the admin's MFA is not the subject
        async with _client(create_app()) as c:
            async def add(url):
                return await c.post("/api/repos/repos", json={
                    "profile": "rb_setting", "url": url, "branch": "17.0"})

            async def allow(*hosts):
                return await c.patch(f"/api/admin/settings/{SETTING}",
                                     json={"value": list(hosts), "reason": "test"})

            assert (await add("https://git.corp/org/one.git")).status_code == 400
            assert (await allow("https://git.corp/")).status_code == 422
            assert (await allow("github.com", "Git.Corp")).status_code == 200
            assert (await add("https://git.corp/org/one.git")).status_code == 200
            assert (await allow("github.com")).status_code == 200
            assert (await add("https://git.corp/org/two.git")).status_code == 400


@pytest.mark.asyncio
async def test_a_repository_on_a_closed_host_can_still_get_another_branch(
    world, popen, allow_git_hosts,
):
    """The edit form sends the URL back unchanged."""
    pid = _profile("rb_closed")
    rid = _repo(pid, "edited")
    (repo,) = _stored(pid)
    allow_git_hosts("github.com")
    async with await _as("rb_admin") as c:
        resp = await c.patch(f"/api/repos/repos/{rid}",
                             json={"url": repo["url"], "branch": "16.0"})

    assert resp.status_code == 200, resp.text
    assert _stored(pid)[0]["branch"] == "16.0"


@pytest.mark.asyncio
async def test_an_edit_stores_stripped_values_and_refuses_an_empty_branch(world, popen):
    pid = _profile("rb_edit")
    rid = _repo(pid, "edited")
    async with await _as("rb_admin") as c:
        empty = await c.patch(f"/api/repos/repos/{rid}", json={"branch": "  "})
        edited = await c.patch(f"/api/repos/repos/{rid}",
                               json={"url": f"  {HTTPS_B} ", "branch": " 16.0 "})

    assert empty.status_code == 400 and "Branch" in empty.json()["error"]
    assert edited.status_code == 200, edited.text
    (repo,) = _stored(pid)
    assert (repo["url"], repo["branch"]) == (HTTPS_B, "16.0")


# --- a profile somebody else holds ----------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/repos/repos",
     {"profile": "rb_held", "url": HTTPS_B, "branch": "17.0"}),
    ("POST", "/api/repos/profiles/{profile}/repos",
     {"branch": "17.0", "repos": [{"url": HTTPS_B}]}),
    ("PATCH", "/api/repos/repos/{repo}", {"url": HTTPS_B}),
    ("PATCH", "/api/repos/profiles/{profile}", {"name": "rb_held_2"}),
    ("PATCH", "/api/profiles/{profile}/tenant", {"tenant_id": None, "confirm_shared": True}),
    ("PATCH", "/api/repos/{repo}/tenant", {"tenant_id": None}),
    ("POST", "/api/repos/profiles",
     {"name": "rb_child", "version": "17.0", "parent_id": "{profile}", "shared": True}),
])
async def test_a_request_waiting_for_a_profile_lets_the_others_through(
    world, popen, method, path, body,
):
    pid = _profile("rb_held")
    rid = _repo(pid, "alpha")
    path = path.format(profile=pid, repo=rid)
    body = {k: pid if v == "{profile}" else v for k, v in body.items()}
    released = threading.Event()
    holder = psycopg2.connect(get_test_dsn())
    with holder.cursor() as cur:
        cur.execute("SELECT 1 FROM profiles WHERE id = %s FOR UPDATE", (pid,))

    def release():
        released.set()
        holder.rollback()

    # On a thread: a handler that blocks the event loop must not hang the test.
    timer = threading.Timer(4, release)
    try:
        async with await _as("rb_admin") as c:
            timer.start()
            waiting = asyncio.create_task(c.request(method, path, json=body))
            await asyncio.sleep(0.5)
            other = await c.get("/api/repos/ssh-keys-list")
            assert other.status_code == 200
            assert not released.is_set(), "the other request had to wait for the profile"
            assert not waiting.done(), "precondition: this request waits for the profile"
            done = await waiting
        assert done.status_code < 500, done.text
    finally:
        timer.cancel()
        holder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/repos/repos",
     {"profile": "rb_gone", "url": HTTPS_B, "branch": "17.0"}),
    ("PATCH", "/api/repos/repos/{repo}", {"url": HTTPS_B}),
    ("PATCH", "/api/repos/repos/{repo}", {"branch": "16.0"}),
    ("PATCH", "/api/repos/profiles/{profile}", {"name": "rb_gone_2"}),
    ("PATCH", "/api/repos/profiles/{profile}/parent", {"parent_id": None}),
    ("PATCH", "/api/profiles/{profile}/tenant", {"tenant_id": None, "confirm_shared": True}),
    ("PATCH", "/api/repos/{repo}/tenant", {"tenant_id": None}),
    ("DELETE", "/api/repos/profiles/{profile}", None),
])
async def test_a_request_whose_profile_is_deleted_while_it_waits_says_not_found(
    world, popen, method, path, body,
):
    pid = _profile("rb_gone")
    rid = _repo(pid, "alpha")
    holder = psycopg2.connect(get_test_dsn())
    try:
        with holder.cursor() as cur:  # what a deletion of the profile does
            cur.execute("SELECT 1 FROM profiles WHERE id = %s FOR UPDATE", (pid,))
            cur.execute("DELETE FROM profiles WHERE id = %s", (pid,))
        async with await _as("rb_admin") as c:
            timer = threading.Timer(1.5, holder.commit)
            timer.start()
            resp = await c.request(method, path.format(profile=pid, repo=rid), json=body)
            timer.join()
    finally:
        holder.close()

    assert resp.status_code == 404, resp.text
    assert "not found" in resp.text.lower()


# --- one repository per clone directory ----------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("second", [
    {"url": "https://example.invalid/fork/alpha", "branch": "17.0"},  # same last name
    {"url": HTTPS_A, "branch": "16.0"},                               # another branch
])
async def test_a_second_repository_for_one_clone_directory_is_refused(world, popen, second):
    pid = _profile("rb_one_dir")
    first = {"url": HTTPS_A, "branch": "17.0"}
    async with await _as("rb_admin") as c:
        batch = await c.post(f"/api/repos/profiles/{pid}/repos",
                             json={"repos": [first, second]})
        single = await c.post("/api/repos/repos",
                              json={"profile": "rb_one_dir", **second})

    added, refused = batch.json()["results"]
    assert (added["status"], refused["status"]) == ("added", "invalid")
    assert HTTPS_A in refused["error"] and "branch 17.0" in refused["error"]
    assert single.status_code == 409, single.text
    assert single.json()["error"] == refused["error"]
    assert [(r["url"], r["branch"]) for r in _stored(pid)] == [(HTTPS_A, "17.0")]


@pytest.mark.asyncio
async def test_an_edit_cannot_move_a_repository_onto_anothers_clone_directory(world, popen):
    pid = _profile("rb_edit_dir")
    async with await _as("rb_admin") as c:
        await c.post(f"/api/repos/profiles/{pid}/repos", json={
            "branch": "17.0", "repos": [{"url": HTTPS_A}, {"url": HTTPS_B}]})
        _first, second = _stored(pid)
        onto = await c.patch(f"/api/repos/repos/{second['id']}",
                             json={"url": "https://example.invalid/fork/alpha.git"})
        # its own directory under another spelling stays allowed
        own = await c.patch(f"/api/repos/repos/{second['id']}",
                            json={"url": "https://example.invalid/org/beta"})

    assert onto.status_code == 409 and HTTPS_A in onto.json()["error"]
    assert own.status_code == 200, own.text
    assert [r["url"] for r in _stored(pid)] == [HTTPS_A, "https://example.invalid/org/beta"]


@pytest.mark.asyncio
async def test_a_repository_registered_by_path_still_owns_the_directory_its_url_names(
    world, popen,
):
    """A row checked out somewhere else is cloned into the managed directory
    by the cloner, so no second repository may take that directory."""
    pid = _profile("rb_by_path")
    _repo(pid, "alpha")   # url .../alpha.git, local_path /nonexistent/alpha
    async with await _as("rb_admin") as c:
        resp = await c.post("/api/repos/repos", json={
            "profile": "rb_by_path", "url": HTTPS_A, "branch": "16.0"})

    assert resp.status_code == 409, resp.text
    assert len(_stored(pid)) == 1


@pytest.mark.asyncio
async def test_each_profile_has_its_own_clone_directories(world, popen):
    pids = [_profile("rb_left"), _profile("rb_right")]
    async with await _as("rb_admin") as c:
        answers = [
            await c.post(f"/api/repos/profiles/{pid}/repos",
                         json={"branch": "17.0", "repos": [{"url": HTTPS_A}]})
            for pid in pids
        ]

    assert [a.json()["added"] for a in answers] == [1, 1]


# --- index a profile ---------------------------------------------------------


def _repo(profile_id: int, slug: str) -> int:
    from src.db.pg import repo_store

    return repo_store().add_repo(
        profile_id=profile_id, url=f"https://example.invalid/{slug}.git", branch="17.0",
        local_path=f"/nonexistent/{slug}",
    )


@pytest.mark.asyncio
async def test_indexing_a_profile_starts_one_job_and_a_second_click_names_it(world, popen):
    pid = _profile("rb_index")
    _repo(pid, "a")
    _repo(pid, "b")
    async with await _as("rb_admin") as c:
        started = await c.post(f"/api/repos/profiles/{pid}/index",
                               json={"full": "on", "no_embed": "on", "max_workers": "2"})
        again = await c.post(f"/api/repos/profiles/{pid}/index", json={})

    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]
    assert started.json()["ok"] is True
    assert "every repository of profile rb_index" in started.json()["message"]
    popen.assert_called_once()
    argv = popen.call_args.args[0]
    assert argv[argv.index("--profile") + 1] == "rb_index"
    assert argv[argv.index("--max-workers") + 1] == "2"
    assert "--full" in argv and "--no-embed" in argv and "--all" not in argv
    assert again.status_code == 200, again.text
    assert again.json()["already_running"] is True and again.json()["job_id"] == job_id
    assert "all its repositories are included" in again.json()["message"]
    assert _job_count(world["pg"]) == 1
    assert [(t, ok) for t, ok, _d in _audit_rows(world["pg"], "operations.index_profile")] == [
        (str(pid), True), (str(pid), True)]


@pytest.mark.asyncio
async def test_a_run_that_misses_one_repository_of_the_profile_is_a_conflict(world, popen):
    pid = _profile("rb_late")
    _repo(pid, "before")
    async with await _as("rb_admin") as c:
        with profile_lock_session() as lock:  # the run's session starts here
            _repo(pid, "after")
            lock("rb_late")
            resp = await c.post(f"/api/repos/profiles/{pid}/index", json={})

    assert resp.status_code == 409, resp.text
    assert "one of its repositories was added" in resp.json()["error"]
    assert "Index again when it finishes" in resp.json()["error"]
    assert resp.json()["job_id"] is None
    popen.assert_not_called()


@pytest.mark.asyncio
async def test_a_profile_without_repositories_of_its_own_is_not_indexed(world, popen):
    parent = _profile("rb_parent")
    _repo(parent, "inherited")
    empty = _profile("rb_child", parent_id=parent)
    async with await _as("rb_admin") as c:
        resp = await c.post(f"/api/repos/profiles/{empty}/index", json={})
        missing = await c.post("/api/repos/profiles/999999/index", json={})
        bad_workers = await c.post(f"/api/repos/profiles/{parent}/index",
                                   json={"max_workers": "9"})

    assert resp.status_code == 400, resp.text
    assert "no repositories" in resp.json()["error"]
    assert missing.status_code == 404
    assert bad_workers.status_code == 422
    popen.assert_not_called()
    assert _job_count(world["pg"]) == 0


@pytest.mark.asyncio
async def test_a_member_indexes_their_own_profile_only(world, popen):
    mine = _profile("rb_mine", tenant_id=world["t1"])
    theirs = _profile("rb_theirs", tenant_id=world["t2"])
    shared = _profile("rb_common")
    for pid, slug in ((mine, "m"), (theirs, "t"), (shared, "s")):
        _repo(pid, slug)
    async with await _as("rb_member") as c:
        refused = [
            await c.post(f"/api/repos/profiles/{pid}/index", json={})
            for pid in (theirs, shared)
        ]
        assert _job_count(world["pg"]) == 0
        allowed = await c.post(f"/api/repos/profiles/{mine}/index", json={})

    assert [r.status_code for r in refused] == [403, 403]
    assert allowed.status_code == 200, allowed.text
    popen.assert_called_once()


# --- no index start while a clone is running -----------------------------------


@contextmanager
def _clone_running(repo_id: int):
    """Hold the repo's git lock the way the cloner does, on its own session."""
    from src.clone_ops import repo_git_lock
    from src.db.pg import get_pool

    conn = psycopg2.connect(get_pool().dsn)
    conn.autocommit = True
    try:
        with repo_git_lock(conn, repo_id):
            yield
    finally:
        conn.close()


def _head_sha(repo_id: int) -> str | None:
    from src.db.pg import repo_store

    return repo_store().get_repo_by_id(repo_id)["head_sha"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [
    "/api/repos/repos/{idle}/index",
    "/api/repos/profiles/{profile}/index",
    "/api/repos/repos/{idle}/reset-embed",
    "/api/repos/index-all",
])
async def test_no_index_run_starts_while_a_repo_of_the_profile_is_being_cloned(
    world, popen, path,
):
    from src.db.pg import repo_store

    pid = _profile("rb_cloning")
    idle, cloning = _repo(pid, "idle"), _repo(pid, "cloning")
    repo_store().update_repo_head_sha(idle, "a" * 40)
    async with await _as("rb_admin") as c:
        with _clone_running(cloning):
            resp = await c.post(path.format(idle=idle, profile=pid), json={})

    assert resp.status_code == 409, resp.text
    error = resp.json()["error"]
    assert "cloning.git" in error and "being cloned" in error and "\n" not in error
    popen.assert_not_called()
    assert _job_count(world["pg"]) == 0
    assert _head_sha(idle) == "a" * 40


@pytest.mark.asyncio
async def test_a_clone_that_died_or_belongs_to_another_profile_blocks_nothing(world, popen):
    from src.db.pg import repo_store

    pid, other = _profile("rb_stale"), _profile("rb_busy")
    died, elsewhere = _repo(pid, "died"), _repo(other, "elsewhere")
    repo_store().set_clone_status(died, "pending")   # no process holds its lock
    async with await _as("rb_admin") as c:
        with _clone_running(elsewhere):
            resp = await c.post(f"/api/repos/profiles/{pid}/index", json={})

    assert resp.status_code == 200, resp.text
    popen.assert_called_once()


@pytest.mark.asyncio
async def test_a_run_fetching_a_repo_is_reported_as_running_not_as_a_clone(world, popen):
    pid = _profile("rb_fetching")
    rid = _repo(pid, "fetched")
    async with await _as("rb_admin") as c:
        with profile_lock_session() as lock, _clone_running(rid):
            lock("rb_fetching")
            resp = await c.post(f"/api/repos/profiles/{pid}/index", json={})

    assert resp.status_code == 200, resp.text
    assert resp.json()["already_running"] is True


# --- what each checkout is, and what clone-all does about it ---------------------


def _row(pid: int, slug: str, local_path, status: str = "manual") -> int:
    from src.db.pg import repo_store

    return repo_store().add_repo(
        profile_id=pid, url=f"https://example.invalid/o/{slug}.git", branch="17.0",
        local_path=str(local_path), clone_status=status,
    )


@pytest.fixture
def checkouts(world, tmp_path, monkeypatch):
    """A profile holding one repository of every kind, registered before the
    profile got its current name."""
    from src.db.pg import repo_store
    from src.git_utils import default_clone_dir

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    pid = _profile("rb_old_name", tenant_id=world["t1"])

    def managed(slug):
        return default_clone_dir("rb_old_name", f"https://example.invalid/o/{slug}.git")

    mine = tmp_path / "operator"
    mine.mkdir()
    (mine / "file").write_text("x")
    ids = {
        "present": _row(pid, "present", mine),
        "never": _row(pid, "never", managed("never")),
        "failed": _row(pid, "failed", managed("failed"), "error"),
        "died": _row(pid, "died", managed("died"), "pending"),
        "vanished": _row(pid, "vanished", managed("vanished"), "cloned"),
        "unmounted": _row(pid, "unmounted", tmp_path / "mnt" / "unmounted"),
        "busy": _row(pid, "busy", managed("busy")),
    }
    repo_store().update_profile(pid, name="rb_new_name")
    return {"profile": pid, "ids": ids, "operator_dir": mine}


EXPECTED = {
    "present": "present", "never": "missing", "failed": "missing", "died": "missing",
    "vanished": "unavailable", "unmounted": "unavailable", "busy": "cloning",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("viewer", ["rb_admin", "rb_member"])
async def test_the_listing_says_what_each_checkout_is(checkouts, popen, viewer):
    ids = checkouts["ids"]
    async with await _as(viewer) as c:
        with _clone_running(ids["busy"]):
            listing = (await c.get("/api/repos/profiles")).json()

    (profile,) = [p for p in listing["profiles"] if p["id"] == checkouts["profile"]]
    rows = {r["id"]: r for r in profile["repos"]}
    assert {name: rows[rid]["checkout"] for name, rid in ids.items()} == EXPECTED
    if viewer == "rb_member":
        assert {r["local_path"] for r in rows.values()} == {None}


@pytest.mark.asyncio
async def test_clone_all_clones_the_missing_checkouts_only(checkouts, popen):
    from src.db.pg import repo_store

    ids = checkouts["ids"]
    async with await _as("rb_admin") as c:
        with _clone_running(ids["busy"]):
            resp = await c.post(f"/api/repos/profiles/{checkouts['profile']}/clone-all")

    assert resp.status_code == 200, resp.text
    assert resp.json()["spawned"] == 3
    assert sorted(_cloned_ids(popen)) == sorted(
        ids[name] for name in ("never", "failed", "died"))
    kept = repo_store().get_repo_by_id(ids["present"])
    assert kept["local_path"] == str(checkouts["operator_dir"])
    assert kept["clone_status"] == "manual"


@pytest.mark.asyncio
async def test_a_run_starting_while_the_listing_is_read_is_never_half_reported(
    world, popen,
):
    """A repository shows as being cloned by a run only together with that run."""
    from src.clone_ops import repo_git_lock
    from src.db import pg as pg_mod

    pid = _profile("rb_race")
    rid = _repo(pid, "raced")
    real_peek = pg_mod.advisory_lock_holders
    other = psycopg2.connect(pg_mod.get_pool().dsn)
    other.autocommit = True
    repo_lock = repo_git_lock(other, rid)
    started: list[bool] = []
    try:
        with profile_lock_session() as lock:

            def peek_then_a_run_starts(conn, lock_ids):
                answer = real_peek(conn, list(lock_ids))
                if not started:  # right after the listing's first look at the locks
                    started.append(True)
                    lock("rb_race")
                    repo_lock.__enter__()
                return answer

            async with await _as("rb_admin") as c:
                with mock.patch.object(
                    pg_mod, "advisory_lock_holders", peek_then_a_run_starts,
                ):
                    during = (await c.get("/api/repos/profiles")).json()
                after = (await c.get("/api/repos/profiles")).json()
            repo_lock.__exit__(None, None, None)
    finally:
        other.close()

    def row(listing):
        (profile,) = [p for p in listing["profiles"] if p["id"] == pid]
        return profile["repos"][0]

    assert not (row(during)["checkout"] == "cloning" and row(during)["index_run"] is None)
    assert row(after)["checkout"] == "cloning" and row(after)["index_run"] is not None

