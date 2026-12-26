# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every time the product stores is an instant (migration 0009).

- no table of ours has a zone-less timestamp column;
- existing rows keep their instant, whatever zone the PostgreSQL server is in;
- on a UTC server the change rewrites no table, so it is quick with real data;
- the times the API sends for the admin and account pages carry an offset.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import psycopg2
import pytest

from src.db.migrate import _MIGRATIONS_DIR, run_migrations
from src.web_ui.app import create_app
from tests.conftest import get_test_dsn

pytestmark = pytest.mark.postgres

_FORWARD = (_MIGRATIONS_DIR / "0009_timestamps_with_zone.sql").read_text()
_ROLLBACK = (_MIGRATIONS_DIR / "0009_timestamps_with_zone.rollback.sql").read_text()

_CONVERTED = [
    ("api_keys", "created_at"), ("api_keys", "last_used_at"),
    ("embeddings", "indexed_at"), ("profiles", "created_at"),
    ("repos", "created_at"), ("repos", "last_indexed_at"),
    ("ssh_key_pairs", "created_at"), ("usage_log", "called_at"),
    ("webui_users", "created_at"),
]


@pytest.fixture
def migrated(clean_pg):
    run_migrations(clean_pg)
    return clean_pg


def _rows(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _run_script(conn, sql):
    """In one transaction, as yoyo applies a migration (SET LOCAL needs one)."""
    with conn.cursor() as cur:
        cur.execute("BEGIN;" + sql + "COMMIT;")


def _zoneless(conn) -> set[tuple[str, str]]:
    """Zone-less columns of every table except yoyo's own."""
    return set(_rows(
        conn,
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND data_type = 'timestamp without time zone'"
        " AND table_name !~ '^_?yoyo'",
    ))


def test_no_table_stores_a_time_without_a_zone(migrated):
    assert _zoneless(migrated) == set()


@pytest.mark.parametrize("zone", ["UTC", "Asia/Ho_Chi_Minh", "America/New_York"])
def test_an_existing_row_keeps_its_instant_in_any_server_zone(migrated, zone):
    """NOW() went into the zone-less column as local time of the server's zone."""
    _run_script(migrated, _ROLLBACK)
    assert _zoneless(migrated) == set(_CONVERTED), "the starting point is the old schema"
    server = psycopg2.connect(get_test_dsn(), options=f"-c TimeZone={zone}")
    server.autocommit = True
    try:
        pid = _rows(
            server,
            "INSERT INTO profiles (name, odoo_version) VALUES ('z_99', '99.0') RETURNING id",
        )[0][0]
        _rows(server, "INSERT INTO repos (profile_id, url, branch, local_path, last_indexed_at)"
                      " VALUES (%s, 'https://git.example/z', '99.0', '/z', NOW()) RETURNING id",
              (pid,))
        _run_script(server, _FORWARD)
        _run_script(server, _FORWARD)  # idempotent
        created, indexed = _rows(server, "SELECT created_at, last_indexed_at FROM repos")[0]
    finally:
        server.close()

    now = datetime.now(UTC)
    for value in (created, indexed):
        assert value.tzinfo is not None
        assert abs(now - value) < timedelta(minutes=5)


def test_on_a_utc_server_no_table_is_rewritten(migrated):
    """A rewrite of embeddings would rebuild its vector index under an
    exclusive lock; the relfilenode changes exactly when a table is rewritten."""
    _run_script(migrated, _ROLLBACK)
    files = (
        "SELECT relname, pg_relation_filenode(oid) FROM pg_class"
        " WHERE relname = ANY(%s) ORDER BY relname"
    )
    names = (sorted({t for t, _ in _CONVERTED}) + ["idx_embeddings_vec"],)
    with migrated.cursor() as cur:
        cur.execute("SET TimeZone = 'UTC'")
    try:
        before = _rows(migrated, files, names)
        _run_script(migrated, _FORWARD)
        assert _rows(migrated, files, names) == before
    finally:
        with migrated.cursor() as cur:
            cur.execute("RESET TimeZone")
    assert _zoneless(migrated) == set()


@pytest.mark.asyncio
async def test_the_times_the_pages_get_name_their_offset(migrated, monkeypatch):
    """Without one the browser reads the value as local time of the viewer."""
    from src.db.pg import auth_store, repo_store

    monkeypatch.setenv("WEBUI_SESSION_SECRET", "test-secret-timestamps-32-bytes!!")
    pid = repo_store().add_profile("z_99", "99.0", shared=True)
    rid = repo_store().add_repo(
        profile_id=pid, url="https://git.example/z", branch="99.0", local_path="/z")
    repo_store().update_repo_head_sha(rid, "a" * 40)
    auth_store().set_user_password("z_user", "hash", is_admin=False)
    user_id = _rows(migrated, "SELECT id FROM webui_users WHERE username = 'z_user'")[0][0]
    raw_key = auth_store().create_api_key("z-key", user_id=user_id)[0]
    assert auth_store().verify_api_key(raw_key)

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        profile = next(p for p in (await client.get("/api/repos/profiles")).json()["profiles"]
                       if p["id"] == pid)
        key = (await client.get("/api/api-keys")).json()["keys"][0]
        users = (await client.get("/api/admin/users")).json()["users"]
        migration = (await client.get("/api/admin/migrations")).json()["migrations"][0]

    sent = {
        "repo indexed": profile["repos"][0]["last_indexed_at"],
        "profile created": profile["created_at"],
        "key created": key["created_at"],
        "key used": key["last_used_at"],
        "user created": users[0]["created_at"],
        "migration applied": migration["applied_at"],
    }
    now = datetime.now(UTC)
    for what, text in sent.items():
        assert text, f"{what}: no time sent"
        instant = datetime.fromisoformat(text)
        assert instant.tzinfo is not None, f"{what}: {text}"
        assert abs(now - instant) < timedelta(minutes=5), f"{what}: {text}"
