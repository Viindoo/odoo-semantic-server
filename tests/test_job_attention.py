# SPDX-License-Identifier: AGPL-3.0-or-later
"""An index job whose run exited 3 is told apart from a clean success.

``index-repo`` exits 3 when it finished and wrote its data, but something needs
an operator (ADR-0056). Its Web UI job ends ``attention``, with what needs
attention, so an admin reads it on the page and not in the server log. A tenant
member learns that something is left to an administrator, never the raw text: it
can name repositories of other tenants.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import src.indexer.__main__ as main_mod
from src.db.migrate import _MIGRATIONS_DIR, run_migrations
from tests.test_web_ui_index_job_visibility import (
    _as,
    _client,
    _profile,
    _real_auth,  # noqa: F401  (autouse: these tests log in for real)
    pg,  # noqa: F401
    world,  # noqa: F401
)

pytestmark = pytest.mark.postgres

BLOCKER = "17.0: shared_mod kept: repo(s) other_tenant_addons (id=9) not synced"


def _run_index_job(conn, monkeypatch, lifecycle: dict) -> tuple[int, int]:
    """``index-repo --job-id`` with a stubbed index step; returns (exit code, job id)."""
    from src.db.pg import job_store

    job_id = job_store().create_job("ix_note")
    monkeypatch.setattr(main_mod, "open_production_pg", lambda: conn)
    monkeypatch.setattr(main_mod.run_stop, "close_unless_held", lambda _pg: None)
    monkeypatch.setattr(main_mod, "_install_sigterm_handler", MagicMock())
    monkeypatch.setattr(
        main_mod, "index_profile", lambda _pg, **kw: {"modules": 1, "lifecycle": lifecycle})
    code = main_mod.main(
        ["index-repo", "--profile", "ix_note", "--no-embed", "--job-id", str(job_id)])
    return code, job_id


@pytest.mark.asyncio
async def test_a_run_that_needs_attention_says_so_and_what_to_the_admin(
    world, pg, monkeypatch,  # noqa: F811
):
    _profile("ix_note", tenant_id=world["t1"])
    code, job_id = _run_index_job(
        pg, monkeypatch, {"needs_attention": True, "undecidable": [BLOCKER]})
    app, admin = await _as("ix_admin")
    member_app, member = await _as("ix_member")
    async with _client(app, admin) as c:
        listed = (await c.get("/api/jobs")).json()["jobs"][0]
        one = (await c.get(f"/api/jobs/{job_id}/status")).json()
    async with _client(member_app, member) as c:
        theirs = await c.get(f"/api/jobs/{job_id}/status")

    assert code == main_mod.EXIT_LIFECYCLE_ATTENTION
    for seen in (listed, one):
        assert seen["status"] == "attention"
        assert BLOCKER in seen["error_msg"]
        assert seen["finished_at"]
    assert theirs.json()["status"] == "attention"
    assert "other_tenant_addons" not in theirs.text
    assert "failed" not in theirs.json()["error_msg"], "the run did not fail"
    assert theirs.json()["error_msg"]


@pytest.mark.asyncio
async def test_a_clean_run_is_done_with_nothing_to_read(world, pg, monkeypatch):  # noqa: F811
    code, job_id = _run_index_job(pg, monkeypatch, {"needs_attention": False})
    app, admin = await _as("ix_admin")
    async with _client(app, admin) as c:
        one = (await c.get(f"/api/jobs/{job_id}/status")).json()
    assert (code, one["status"], one["error_msg"]) == (0, "done", None)


def test_rolling_the_migration_back_keeps_the_jobs(clean_pg):
    """0010 rolled back: the job counts as done and keeps its text; re-applied,
    the status is accepted again."""
    run_migrations(clean_pg)

    def script(name):
        with clean_pg.cursor() as cur:
            cur.execute("BEGIN;" + (_MIGRATIONS_DIR / name).read_text() + "COMMIT;")

    insert = ("INSERT INTO indexer_jobs (profile_name, status, error_msg)"
              " VALUES ('p', 'attention', 'look') ")
    with clean_pg.cursor() as cur:
        cur.execute(insert)
    script("0010_indexer_jobs_attention.rollback.sql")
    with clean_pg.cursor() as cur:
        cur.execute("SELECT status, error_msg FROM indexer_jobs")
        assert cur.fetchall() == [("done", "look")]
    script("0010_indexer_jobs_attention.sql")
    script("0010_indexer_jobs_attention.sql")  # idempotent
    with clean_pg.cursor() as cur:
        cur.execute(insert)
