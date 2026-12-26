# SPDX-License-Identifier: AGPL-3.0-or-later
# tests/browser/admin/test_operations.py
"""Browser tests for the /admin/operations page (Jobs & Operations).

The page rules protected here: jobs come first, the health strip can be
re-checked in place, maintenance actions cannot be double-posted, a restore is
never posted without a confirmation, migrations are collapsed to one line, and
the FERNET rotation is command line only.

Maintenance POSTs are answered by Playwright routes: the FastAPI server is a
separate process, so a real POST would start a real backup, restore or index run.
"""
import re
from datetime import UTC

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.postgres]

OPS_URL = "/admin/operations"


def _open(page, astro_server) -> None:
    page.goto(f"{astro_server}{OPS_URL}")
    page.wait_for_load_state("load")


def _insert_job(pg_conn, profile_name: str, status: str, age_days: int) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO indexer_jobs (profile_name, status, created_at, started_at)"
            " VALUES (%s, %s, now() - make_interval(days => %s),"
            "         now() - make_interval(days => %s))"
            " RETURNING id",
            (profile_name, status, age_days, age_days),
        )
        job_id = cur.fetchone()[0]
    pg_conn.commit()
    return job_id


def _top(page, testid: str) -> float:
    return page.get_by_test_id(testid).bounding_box()["y"]


class TestJobsComeFirst:
    def test_jobs_are_above_every_maintenance_section(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        jobs_top = _top(page, "recent-jobs-list") if page.get_by_test_id(
            "recent-jobs-list").is_visible() else _top(page, "operations-empty-state")
        for section in ("index-core-form", "seed-patterns-form", "backup-form",
                        "restore-form", "migrations-section", "fernet-section"):
            assert jobs_top < _top(page, section), f"{section} is above the jobs"

    def test_a_running_job_is_visible_without_scrolling_behind_newer_jobs(
        self, astro_server, clean_browser, page
    ):
        running = _insert_job(clean_browser, "long_run", "running", age_days=2)
        for n in range(30):
            _insert_job(clean_browser, f"finished_{n}", "done", age_days=1)

        _open(page, astro_server)

        expect(page.get_by_test_id(f"job-status-{running}")).to_be_in_viewport()

    def test_a_started_job_is_brought_into_view(self, astro_server, clean_browser, page):
        # Enough jobs and a short window: the forms are a screen below the jobs.
        for n in range(20):
            _insert_job(clean_browser, f"finished_{n}", "done", age_days=1)
        page.set_viewport_size({"width": 1280, "height": 500})
        _open(page, astro_server)
        job_id = _insert_job(clean_browser, "patterns", "running", age_days=0)
        page.route(
            "**/api/operations/seed-patterns",
            lambda route: route.fulfill(json={"ok": True, "job_id": job_id, "message": "ok"}),
        )

        page.get_by_test_id("seed-patterns-button").click()

        expect(page.get_by_test_id(f"job-status-{job_id}")).to_be_in_viewport()
        expect(page.get_by_test_id("active-job-id")).to_have_text(f"Job #{job_id}: Seed patterns")


class TestAJobThatNeedsAttention:
    def test_it_is_not_shown_as_a_success_and_says_what_to_look_at(
        self, astro_server, clean_browser, page
    ):
        done = _insert_job(clean_browser, "clean_99", "done", age_days=1)
        noted = _insert_job(clean_browser, "noted_99", "attention", age_days=0)
        with clean_browser.cursor() as cur:
            cur.execute("UPDATE indexer_jobs SET error_msg = %s WHERE id = %s",
                        ("undecidable: 99.0: shared_mod", noted))
        _open(page, astro_server)

        badge = page.get_by_test_id(f"job-status-{noted}")
        clean = page.get_by_test_id(f"job-status-{done}")
        expect(badge).to_have_text("needs attention")
        colour = "e => getComputedStyle(e).backgroundColor"
        assert badge.evaluate(colour) != clean.evaluate(colour)
        badge.click()
        expect(page.get_by_test_id(f"job-error-{noted}")).to_have_text(
            "undecidable: 99.0: shared_mod")


class TestHealthStrip:
    def test_every_diagnose_check_has_a_badge(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        for name in ("pg_container_running", "neo4j_container_healthy",
                     "mcp_health", "compose_initdb_mount_type"):
            expect(page.get_by_test_id(f"diagnose-check-{name}")).to_be_visible()

    def test_re_check_shows_the_new_result_without_reloading(
        self, astro_server, clean_browser, page
    ):
        _open(page, astro_server)
        page.evaluate("window.__samePage = true")
        # A failing check answers 503 with the same body as a healthy one.
        page.route(
            "**/api/operations/diagnose",
            lambda route: route.fulfill(status=503, json={
                "overall": "degraded",
                "checks": [{"name": "mcp_health", "status": "error",
                            "detail": "unreachable: connection refused"}],
            }),
        )

        page.get_by_test_id("diagnose-recheck").click()

        expect(page.get_by_test_id("diagnose-check-mcp_health")).to_have_text("MCP error")
        expect(page.get_by_test_id("diagnose-recheck")).to_be_enabled()
        page.get_by_test_id("diagnose-details").locator("summary").click()
        expect(page.get_by_test_id("diagnose-detail-list")).to_contain_text(
            "unreachable: connection refused")
        assert page.evaluate("window.__samePage") is True


class TestNoPresetCard:
    def test_the_page_offers_no_preset_form(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        expect(page.get_by_test_id("apply-preset-form")).to_have_count(0)
        expect(page.get_by_test_id("apply-preset-button")).to_have_count(0)


_ACTIONS = [
    ("index-core", "index-core-button", {"ops-index-core-source-input": "/srv/odoo"}),
    ("seed-patterns", "seed-patterns-button", {}),
    ("backup", "backup-button", {}),
    ("restore", "restore-button", {}),
]


def _choose_bundle(page) -> None:
    page.get_by_test_id("restore-file-input").set_input_files(
        files=[{"name": "bundle.tar.gz", "mimeType": "application/gzip", "buffer": b"x"}])


class TestMaintenanceActions:
    @pytest.mark.parametrize("endpoint,button,fields", _ACTIONS, ids=[a[0] for a in _ACTIONS])
    def test_the_submit_button_is_disabled_while_its_request_is_in_flight(
        self, astro_server, clean_browser, page, endpoint, button, fields
    ):
        _open(page, astro_server)
        held = []
        page.route(f"**/api/operations/{endpoint}", lambda route: held.append(route))
        page.on("dialog", lambda dialog: dialog.accept())
        for testid, value in fields.items():
            page.get_by_test_id(testid).fill(value)
        if endpoint == "index-core" and page.get_by_test_id(
                "ops-index-core-version-input").input_value() == "":
            # A test database holds no indexed version to choose.
            page.get_by_test_id("ops-index-core-version-input").evaluate(
                "s => s.add(new Option('17.0', '17.0', true, true))")
        if endpoint == "restore":
            _choose_bundle(page)

        page.get_by_test_id(button).click()

        expect(page.get_by_test_id(button)).to_be_disabled()
        held[0].fulfill(status=400, json={"error": "refused"})
        expect(page.get_by_test_id(button)).to_be_enabled()
        expect(page.get_by_test_id("flash-banner")).to_contain_text("refused")


class TestRestoreNeedsConfirmation:
    def _submit(self, page, astro_server, *, accept: bool):
        _open(page, astro_server)
        posts, dialogs = [], []

        def answer(route):
            posts.append(route.request)
            route.fulfill(json={"ok": True, "job_id": "j1", "safety_backup": "/b/pre.sql"})

        def on_dialog(dialog):
            dialogs.append(dialog.message)
            dialog.accept() if accept else dialog.dismiss()

        page.route("**/api/operations/restore", answer)
        page.on("dialog", on_dialog)
        _choose_bundle(page)
        page.get_by_test_id("restore-button").click()
        return posts, dialogs

    def test_declining_posts_nothing(self, astro_server, clean_browser, page):
        posts, dialogs = self._submit(page, astro_server, accept=False)

        expect(page.get_by_test_id("restore-button")).to_be_enabled()
        page.wait_for_timeout(500)
        assert len(dialogs) == 1
        assert posts == []

    def test_the_confirmation_names_the_bundle_and_what_it_replaces(
        self, astro_server, clean_browser, page
    ):
        posts, dialogs = self._submit(page, astro_server, accept=True)

        expect(page.get_by_test_id("restore-result")).to_be_visible()
        assert len(posts) == 1
        for named in ("bundle.tar.gz", "PostgreSQL", "Neo4j"):
            assert named in dialogs[0]


class TestMigrationsSection:
    def test_collapsed_to_a_summary_of_count_and_latest(
        self, astro_server, clean_browser, page
    ):
        with clean_browser.cursor() as cur:
            cur.execute("SELECT count(*) FROM _yoyo_migration")
            count = cur.fetchone()[0]
            cur.execute(
                "SELECT migration_id, applied_at_utc FROM _yoyo_migration"
                " ORDER BY applied_at_utc DESC, migration_id DESC LIMIT 1")
            latest, applied_at = cur.fetchone()
        # Stored as naive UTC; the page shows the browser's (this machine's) zone.
        applied_at = applied_at.replace(tzinfo=UTC).astimezone()

        _open(page, astro_server)

        expect(page.get_by_text("Database Migrations")).to_be_visible()
        expect(page.get_by_test_id("migrations-summary")).to_contain_text(
            f"{count} applied, latest {latest} ({applied_at:%Y-%m-%d})")
        expect(page.get_by_test_id("migrations-list")).not_to_be_visible()

    def test_expanding_shows_every_applied_migration(self, astro_server, clean_browser, page):
        with clean_browser.cursor() as cur:
            cur.execute("SELECT count(*) FROM _yoyo_migration")
            count = cur.fetchone()[0]
        _open(page, astro_server)

        page.get_by_test_id("migrations-summary").click()

        expect(page.get_by_test_id("migrations-list")).to_be_visible()
        expect(page.get_by_test_id("migrations-list").locator("tbody tr")).to_have_count(count)
        expect(page.get_by_text(re.compile("read-only", re.IGNORECASE))).to_be_visible()

    def test_migrations_are_read_only(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        expect(page.get_by_test_id("migrations-section")).to_be_visible()
        expect(page.get_by_test_id("migrations-section").locator("button")).to_have_count(0)


class TestFernetRotation:
    def test_opening_the_section_shows_the_command(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        page.get_by_text("FERNET Key Rotation").click()

        expect(page.get_by_test_id("fernet-rotation-cli-hint")).to_contain_text("rotate-fernet")
        expect(page.get_by_test_id("fernet-rotation-cli-hint")).to_be_visible()

    def test_rotation_cannot_be_started_from_the_page(self, astro_server, clean_browser, page):
        _open(page, astro_server)

        expect(page.get_by_test_id("fernet-section")).to_be_visible()
        expect(page.get_by_test_id("fernet-section").locator("button")).to_have_count(0)


class TestJobHistory:
    """Operations lists every Web UI job (not only this browser session's) and
    an admin can open a failed job to read why it failed."""

    def test_a_failed_job_shows_its_error_when_opened(self, astro_server, clean_browser, page):
        pg_conn = clean_browser
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO indexer_jobs (profile_name, status, error_msg, finished_at)"
                " VALUES ('hist_profile', 'error', 'Job stayed queued for 4012345s', now())"
                " RETURNING id"
            )
            job_id = cur.fetchone()[0]
        pg_conn.commit()

        _open(page, astro_server)

        row = page.locator(f"#job-{job_id}")
        expect(row).to_contain_text("Index profile hist_profile", timeout=5000)
        expect(page.get_by_test_id(f"job-status-{job_id}")).to_have_text("error")
        expect(page.get_by_test_id("operations-empty-state")).not_to_be_visible()
        row.locator("summary").click()
        expect(page.get_by_test_id(f"job-error-{job_id}")).to_contain_text(
            "Job stayed queued for 4012345s")
        expect(page.get_by_test_id(f"job-log-{job_id}")).to_contain_text("No log file")
