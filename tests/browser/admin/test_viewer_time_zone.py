# SPDX-License-Identifier: AGPL-3.0-or-later
# tests/browser/admin/test_viewer_time_zone.py
"""Every page shows a stored time in the viewer's time zone, not the server's.

The viewer is in UTC+7 and the instant is late evening UTC, so a page that shows
the stored digits, or reads them as local time, is wrong by a day.
"""
import pytest
from playwright.sync_api import expect

pytestmark = [
    pytest.mark.browser, pytest.mark.postgres,
    pytest.mark.browser_context_args(timezone_id="Asia/Ho_Chi_Minh"),
]

STORED = "2025-03-09 20:05:00+00"
SHOWN = "2025-03-10 03:05"


def _sql(conn, query, params=()):
    with conn.cursor() as cur:
        cur.execute(query, params)


def test_when_a_repository_was_last_indexed(astro_server, clean_browser, page, tmp_path):
    _sql(clean_browser, "WITH p AS (INSERT INTO profiles (name, odoo_version)"
                        " VALUES ('zone_99', '99.0') RETURNING id)"
                        " INSERT INTO repos (profile_id, url, branch, local_path, status,"
                        " last_indexed_at) SELECT id, 'https://git.example.com/z', '99.0', %s,"
                        " 'indexed', %s FROM p", (str(tmp_path), STORED))
    page.goto(f"{astro_server}/admin/repos?profile=zone_99")
    expect(page.get_by_test_id("profile-banner")).to_contain_text(SHOWN)


def test_when_an_api_key_was_created_and_used(astro_server, clean_browser, page):
    _sql(clean_browser, "INSERT INTO api_keys (name, key_hash, key_prefix, created_at,"
                        " last_used_at) VALUES ('zone', 'h', 'osm_z', %s, %s)", (STORED, STORED))
    page.goto(f"{astro_server}/admin/api-keys")
    expect(page.get_by_test_id("api-key-row").get_by_text(SHOWN)).to_have_count(2)


def test_when_an_ssh_key_was_created(astro_server, clean_browser, page):
    _sql(clean_browser, "INSERT INTO ssh_key_pairs (name, public_key, private_key_encrypted,"
                        " created_at) VALUES ('zone', 'ssh-ed25519 test', 'test', %s)", (STORED,))
    page.goto(f"{astro_server}/admin/ssh-keys")
    expect(page.get_by_text(f"Created {SHOWN}")).to_be_visible()


def test_when_a_user_was_created(astro_server, clean_browser, page):
    # A user of its own: the test admin's age decides whether MFA is enforced.
    _sql(clean_browser, "INSERT INTO webui_users (username, password_hash, created_at)"
                        " VALUES ('zone-user', 'x', %s)", (STORED,))
    try:
        page.goto(f"{astro_server}/admin/users")
        expect(page.get_by_role("row").filter(has_text="zone-user")).to_contain_text(SHOWN)
    finally:
        _sql(clean_browser, "DELETE FROM webui_users WHERE username = 'zone-user'")
