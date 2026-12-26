# SPDX-License-Identifier: AGPL-3.0-or-later
# tests/browser/admin/test_repos.py
"""Browser tests for /admin/repos, the Profiles & Repositories page, and for the
index-core / seed-patterns forms of /admin/operations.

Profiles and repositories a test only needs to exist are inserted in the
database; what the page itself does is driven through the page. Adding
repositories starts no clone, and an index run ends before it clones anything:
the test server has no graph database.

Selectors use data-testid or roles, never wording that may change.
"""
import json
import re
import unittest.mock as mock
from contextlib import contextmanager

import psycopg2
import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.postgres]

REPOS_URL = "/admin/repos"
OPS_URL = "/admin/operations"

# The page refreshes every few seconds while something is in progress.
LIVE_TIMEOUT = 15000

HOST = "https://git.example.com/acme"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def db(clean_browser):
    """The test database; child profiles are unlinked before the table wipe."""
    yield clean_browser
    clean_browser.rollback()
    with clean_browser.cursor() as cur:
        cur.execute("UPDATE profiles SET parent_profile_id = NULL")
    clean_browser.commit()


def _sql(conn, query, params=()):
    with conn.cursor() as cur:
        cur.execute(query, params)
        row = cur.fetchone() if cur.description else None
    conn.commit()
    return row[0] if row else None


def _profile(conn, name, version="99.0", parent=None):
    return _sql(
        conn,
        "INSERT INTO profiles (name, odoo_version, parent_profile_id)"
        " VALUES (%s, %s, %s) RETURNING id",
        (name, version, parent),
    )


def _repo(
    conn, profile_id, name, *,
    branch="99.0", indexed=False, clone_status="manual", checkout=None,
):
    """The repository HOST/name; *indexed*: a successful index run is on record.

    *checkout*: an existing directory that is its checkout. Without one the row
    points at the directory the server would clone into, which does not exist.
    """
    from src.git_utils import default_clone_dir

    profile = _sql(conn, "SELECT name FROM profiles WHERE id = %s", (profile_id,))
    url = f"{HOST}/{name}"
    return _sql(
        conn,
        "INSERT INTO repos (profile_id, url, branch, local_path, clone_status, status,"
        " last_indexed_at, head_sha, presence_head_sha)"
        " VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() END, %s, %s) RETURNING id",
        (profile_id, url, branch, str(checkout or default_clone_dir(profile, url)), clone_status,
         "indexed" if indexed else "pending", indexed,
         "a" * 40 if indexed else None, "a" * 40 if indexed else None),
    )


def _ssh_key(conn, name):
    return _sql(
        conn,
        "INSERT INTO ssh_key_pairs (name, public_key, private_key_encrypted)"
        " VALUES (%s, 'ssh-ed25519 test', 'test') RETURNING id",
        (name,),
    )


def _open(page, astro_server, profile=None):
    """Open the page and mark the document, so a reload is detectable."""
    page.goto(f"{astro_server}{REPOS_URL}" + (f"?profile={profile}" if profile else ""))
    expect(page.locator("astro-island[ssr]")).to_have_count(0, timeout=10000)  # hydrated
    page.evaluate("window.__loadedOnce = true")


def _assert_not_reloaded(page):
    assert page.evaluate("window.__loadedOnce === true"), "the page reloaded itself"


def _assert_no_message(page):
    """No message is on screen now; waiting for it to be hidden would let one that
    hides itself pass."""
    assert not page.get_by_test_id("flash-banner").is_visible()


def _banner(page):
    return page.get_by_test_id("profile-banner")


def _expect_banner(page, state, timeout=8000):
    expect(_banner(page)).to_have_attribute("data-state", state, timeout=timeout)


def _profile_row(page, name):
    return page.get_by_test_id("profile-row").filter(has_text=re.compile(rf"^{name}\D"))


def _listed(page):
    return [
        re.match(r"\w+?(?=Indexed|Indexing|Needs|No repo)", row.text_content()).group(0)
        for row in page.get_by_test_id("profile-row").all()
    ]


def _menu(page, menu_testid, item_testid):
    page.get_by_test_id(menu_testid).click()
    page.get_by_test_id(item_testid).click()


def _paste_urls(page, urls):
    page.get_by_test_id("add-repos-button").click()
    page.get_by_test_id("add-repos-mode-paste").click()
    page.get_by_test_id("repos-url-input").fill("\n".join(urls))


@contextmanager
def _holding(conn, lock_id):
    """Hold an advisory lock on a connection of its own."""
    holder = psycopg2.connect(conn.dsn, password=conn.info.password)
    holder.autocommit = True
    try:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
        yield
    finally:
        holder.close()


def _run_outside_the_web_ui(conn, profile_name):
    """What a CLI or scheduled index run of the profile holds."""
    from src.indexer.pipeline import _profile_lock_id

    return _holding(conn, _profile_lock_id(profile_name))


def _git_operation(conn, repo_id):
    """What a clone or a fetch of the repository holds."""
    from src.clone_ops import repo_lock_id

    return _holding(conn, repo_lock_id(repo_id))


def _expect_checkout(page, repo_id, state, timeout=8000):
    expect(page.get_by_test_id(f"repo-clone-status-{repo_id}")).to_have_attribute(
        "data-state", state, timeout=timeout)


def _broken_words(page, selector):
    """The words of the matching elements that a line break splits."""
    return page.evaluate("""(selector) => {
      const out = [];
      for (const cell of document.querySelectorAll(selector)) {
        const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
        while (walk.nextNode()) {
          for (const m of walk.currentNode.data.matchAll(/\\w+/g)) {
            const word = document.createRange();
            word.setStart(walk.currentNode, m.index);
            word.setEnd(walk.currentNode, m.index + m[0].length);
            if (word.getClientRects().length > 1) out.push(m[0]);
          }
        }
      }
      return out;
    }""", selector)


# ---------------------------------------------------------------------------
# The list of profiles
# ---------------------------------------------------------------------------

class TestProfileList:
    def test_versions_are_listed_newest_first_with_children_under_their_parent(
        self, astro_server, db, page
    ):
        base = _profile(db, "base_99")
        _profile(db, "old_9", version="9.0")
        std = _profile(db, "std_99", parent=base)
        _profile(db, "team_99", parent=std)
        _open(page, astro_server)

        groups = page.get_by_test_id("profile-version-group")
        assert [g.get_attribute("data-version") for g in groups.all()] == ["99.0", "9.0"]
        rows = groups.first.get_by_test_id("profile-row").all()
        assert [r.get_attribute("data-depth") for r in rows] == ["0", "1", "2"]
        assert _listed(page) == ["base_99", "std_99", "team_99", "old_9"]

    def test_search_finds_a_profile_by_its_name_or_by_a_repository(self, astro_server, db, page):
        _repo(db, _profile(db, "alpha_99"), "webshop")
        _profile(db, "beta_99")
        _open(page, astro_server)

        page.get_by_test_id("profile-search").fill("BETA")
        expect(page.get_by_test_id("profile-row")).to_have_count(1)
        assert _listed(page) == ["beta_99"]
        page.get_by_test_id("profile-search").fill("webshop")
        expect(_profile_row(page, "alpha_99")).to_be_visible()
        assert _listed(page) == ["alpha_99"]

    def test_needs_attention_lists_only_profiles_with_something_to_act_on(
        self, astro_server, db, page, tmp_path
    ):
        done = {"indexed": True, "checkout": tmp_path}
        _repo(db, _profile(db, "fine_99"), "fine", clone_status="cloned", **done)
        # Registered by path; the row of a clone that died; an old clone failure.
        for old in ("manual", "pending", "error"):
            _repo(db, _profile(db, f"fine_{old}_99"), old, clone_status=old, **done)
        _repo(db, _profile(db, "todo_99"), "todo")
        _repo(db, _profile(db, "noclone_99"), "noclone", indexed=True, clone_status="error")
        _repo(db, _profile(db, "gone_99"), "gone", indexed=True, clone_status="cloned")
        noted = _repo(db, _profile(db, "noted_99"), "noted", clone_status="cloned", **done)
        _sql(db, "UPDATE repos SET lifecycle_attention = 'look here' WHERE id = %s", (noted,))
        _profile(db, "empty_99")
        _open(page, astro_server)

        page.get_by_test_id("profile-filter-attention").click()
        expect(page.get_by_test_id("profile-row")).to_have_count(4)
        assert sorted(_listed(page)) == ["gone_99", "noclone_99", "noted_99", "todo_99"]

    def test_the_selected_profile_survives_reload_and_the_back_button(
        self, astro_server, db, page
    ):
        _profile(db, "one_99")
        _profile(db, "two_99")
        _open(page, astro_server, "one_99")

        _profile_row(page, "two_99").click()
        expect(page.get_by_test_id("profile-name")).to_have_text("two_99")
        page.reload()
        expect(page.get_by_test_id("profile-name")).to_have_text("two_99")
        page.go_back()
        expect(page.get_by_test_id("profile-name")).to_have_text("one_99")

    def test_a_profile_opened_by_link_is_visible_in_a_long_list(self, astro_server, db, page):
        for major in range(99, 59, -1):
            _profile(db, f"long_{major}", version=f"{major}.0")
        _open(page, astro_server, "long_60")
        expect(_profile_row(page, "long_60")).to_be_in_viewport()

    def test_an_unknown_profile_in_the_link_is_said_and_the_list_stays_usable(
        self, astro_server, db, page
    ):
        _profile(db, "real_99")
        _open(page, astro_server, "gone_99")
        expect(page.get_by_test_id("profile-not-found")).to_contain_text("gone_99")
        _profile_row(page, "real_99").click()
        expect(page.get_by_test_id("profile-name")).to_have_text("real_99")


# ---------------------------------------------------------------------------
# Profiles: create, edit, parent, delete
# ---------------------------------------------------------------------------

class TestProfiles:
    def test_the_first_profile_is_created_and_asks_for_repositories(self, astro_server, db, page):
        _open(page, astro_server)
        expect(page.get_by_test_id("profiles-empty-state")).to_be_visible()
        expect(page.get_by_test_id("index-all-button")).to_have_count(0)

        page.get_by_test_id("new-profile-button").click()
        # No version is registered yet: the new series is typed.
        page.get_by_test_id("profile-version-other-input").fill("99.0")
        page.get_by_test_id("profile-tenant-input").select_option("__shared__")
        page.get_by_test_id("profile-name-input").fill("first_99")
        page.once("dialog", lambda d: d.accept())
        page.get_by_test_id("add-profile-button").click()

        expect(page.get_by_test_id("profile-name")).to_have_text("first_99", timeout=8000)
        _expect_banner(page, "empty")
        assert page.url.endswith("?profile=first_99")
        _assert_not_reloaded(page)

    def test_a_profile_is_not_created_without_an_owner(self, astro_server, db, page):
        _profile(db, "base_99")
        _open(page, astro_server)
        page.get_by_test_id("new-profile-button").click()
        page.get_by_test_id("profile-name-input").fill("ownerless_99")
        page.get_by_test_id("add-profile-button").click()

        expect(page.get_by_test_id("add-profile-form-error")).to_be_visible()
        assert _sql(db, "SELECT count(*) FROM profiles") == 1

    def test_a_child_takes_the_version_and_the_tenant_of_its_private_parent(
        self, astro_server, db, page
    ):
        tenant = _sql(db, "INSERT INTO tenants (name) VALUES ('Browser Test Co')"
                          " ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id")
        parent = _profile(db, "private_98", version="98.0")
        _profile(db, "newer_99")
        _sql(db, "UPDATE profiles SET tenant_id = %s WHERE id = %s", (tenant, parent))
        _open(page, astro_server)

        page.get_by_test_id("new-profile-button").click()
        page.get_by_test_id("profile-parent-input").select_option(str(parent))
        expect(page.get_by_test_id("profile-version-input")).to_be_disabled()
        expect(page.get_by_test_id("profile-tenant-input")).to_be_disabled()
        page.get_by_test_id("profile-name-input").fill("child_98")
        page.get_by_test_id("add-profile-button").click()

        expect(page.get_by_test_id("profile-name")).to_have_text("child_98", timeout=8000)
        with db.cursor() as cur:
            cur.execute("SELECT odoo_version, tenant_id, parent_profile_id FROM profiles"
                        " WHERE name = 'child_98'")
            assert cur.fetchone() == ("98.0", tenant, parent)
        db.commit()

    def test_a_rename_keeps_the_profile_selected(self, astro_server, db, page):
        pid = _profile(db, "before_99")
        _open(page, astro_server, "before_99")
        page.get_by_test_id(f"edit-profile-button-{pid}").click()
        page.get_by_test_id("profile-name-input").fill("after_99")
        page.get_by_test_id("edit-profile-save").click()

        expect(page.get_by_test_id(f"edit-profile-form-{pid}")).to_have_count(0, timeout=8000)
        expect(page.get_by_test_id("profile-name")).to_have_text("after_99")
        assert page.url.endswith("?profile=after_99")
        assert _sql(db, "SELECT name FROM profiles WHERE id = %s", (pid,)) == "after_99"

    def test_a_refused_edit_says_why_and_changes_nothing(self, astro_server, db, page):
        pid = _profile(db, "mine_99")
        _profile(db, "taken_99")
        _open(page, astro_server, "mine_99")
        page.get_by_test_id(f"edit-profile-button-{pid}").click()
        page.get_by_test_id("profile-name-input").fill("taken_99")
        page.get_by_test_id("edit-profile-save").click()

        expect(page.get_by_test_id(f"edit-profile-form-{pid}-error")).to_be_visible(timeout=8000)
        expect(page.get_by_test_id("profile-name")).to_have_text("mine_99")
        assert _sql(db, "SELECT name FROM profiles WHERE id = %s", (pid,)) == "mine_99"

    def test_a_new_parent_is_applied_only_after_confirmation(self, astro_server, db, page):
        base = _profile(db, "base_99")
        _repo(db, base, "base")
        pid = _profile(db, "team_99")
        child = _profile(db, "below_99", parent=pid)
        other_version = _profile(db, "base_98", version="98.0")
        _open(page, astro_server, "team_99")
        _menu(page, "profile-menu", "change-parent-button")

        select = page.get_by_test_id("profile-parent-select")
        offered = {o.get_attribute("value") for o in select.locator("option").all()}
        assert str(base) in offered
        assert not offered & {str(pid), str(child), str(other_version)}

        select.select_option(str(base))
        expect(page.get_by_test_id("change-parent-effect")).to_contain_text("base_99")
        assert _sql(db, "SELECT parent_profile_id FROM profiles WHERE id = %s", (pid,)) is None
        page.get_by_test_id("change-parent-confirm").click()
        expect(page.get_by_test_id("profile-breadcrumb")).to_contain_text("base_99", timeout=8000)
        expect(page.get_by_test_id("profile-inherited")).to_contain_text("1 from base_99")
        assert _sql(db, "SELECT parent_profile_id FROM profiles WHERE id = %s", (pid,)) == base

    def test_deleting_a_profile_names_its_repositories_and_selects_the_parent(
        self, astro_server, db, page
    ):
        base = _profile(db, "base_99")
        pid = _profile(db, "victim_99", parent=base)
        _repo(db, pid, "doomed")
        _open(page, astro_server, "victim_99")
        _menu(page, "profile-menu", f"delete-profile-button-{pid}")

        expect(page.get_by_test_id("delete-profile-dialog")).to_contain_text("doomed")
        page.get_by_test_id("delete-profile-confirm").click()
        expect(page.get_by_test_id("profile-name")).to_have_text("base_99", timeout=LIVE_TIMEOUT)
        expect(page.get_by_test_id("profile-row")).to_have_count(1, timeout=LIVE_TIMEOUT)
        assert _sql(db, "SELECT count(*) FROM repos") == 0
        _assert_not_reloaded(page)

    def test_a_profile_others_inherit_from_is_not_deleted(self, astro_server, db, page):
        base = _profile(db, "base_99")
        _profile(db, "heir_99", parent=base)
        _open(page, astro_server, "base_99")
        _menu(page, "profile-menu", f"delete-profile-button-{base}")
        expect(page.get_by_test_id("delete-profile-children")).to_contain_text("heir_99")
        expect(page.get_by_test_id("delete-profile-confirm")).to_have_count(0)


# ---------------------------------------------------------------------------
# Adding repositories
# ---------------------------------------------------------------------------

class TestAddRepositories:
    def test_several_urls_are_added_at_once_and_the_profile_then_needs_indexing(
        self, astro_server, db, page
    ):
        pid = _profile(db, "many_99")
        _repo(db, pid, "present")
        _open(page, astro_server, "many_99")
        _paste_urls(page, [
            f"{HOST}/first", f"{HOST}/second", f"{HOST}/present",
            f"{HOST}/first", "not a url",
        ])
        states = [r.get_attribute("data-state")
                  for r in page.get_by_test_id("add-repos-preview-row").all()]
        assert states == ["new", "new", "duplicate", "repeated", "invalid"]

        page.get_by_test_id("add-repos-submit").click()
        expect(page.get_by_test_id("add-repos-dialog")).to_have_count(0, timeout=8000)
        expect(page.get_by_test_id("repo-row")).to_have_count(3)
        _expect_banner(page, "needs_indexing")
        _assert_not_reloaded(page)
        with db.cursor() as cur:
            cur.execute("SELECT url, branch FROM repos WHERE profile_id = %s ORDER BY url", (pid,))
            assert cur.fetchall() == [
                (f"{HOST}/first", "99.0"), (f"{HOST}/present", "99.0"),
                (f"{HOST}/second", "99.0"),
            ]
        db.commit()

    def test_copying_a_profile_takes_the_checked_repositories_at_this_version(
        self, astro_server, db, page
    ):
        source = _profile(db, "acme_98", version="98.0")
        for name in ("keep_a", "keep_b", "leave_out"):
            _repo(db, source, name, branch="98.0")
        target = _profile(db, "acme_99")
        _open(page, astro_server, "acme_99")

        page.get_by_test_id("add-repos-button").click()
        page.get_by_test_id("add-repos-mode-copy").click()
        page.get_by_test_id("add-repos-source").select_option(str(source))
        page.get_by_test_id("add-repos-preview-row").filter(
            has_text="leave_out").get_by_role("checkbox").uncheck()
        page.get_by_test_id("add-repos-submit").click()

        expect(page.get_by_test_id("repo-row")).to_have_count(2, timeout=8000)
        with db.cursor() as cur:
            cur.execute("SELECT url, branch FROM repos WHERE profile_id = %s ORDER BY url",
                        (target,))
            assert cur.fetchall() == [
                (f"{HOST}/keep_a", "99.0"), (f"{HOST}/keep_b", "99.0"),
            ]
        db.commit()

    def test_the_ssh_key_is_required_only_for_an_ssh_url(self, astro_server, db, page):
        _profile(db, "keys_99")
        _ssh_key(db, "key_one")
        _ssh_key(db, "key_two")
        _open(page, astro_server, "keys_99")
        _paste_urls(page, ["https://git.example.com/acme/a.git"])
        key = page.get_by_test_id("repos-ssh-key-input")
        submit = page.get_by_test_id("add-repos-submit")
        expect(key).to_be_visible()
        expect(key).to_have_value("")  # two keys: the admin chooses
        expect(submit).to_be_enabled()

        for url in ("git@git.example.com:acme/a.git", "ssh://git@git.example.com/acme/a.git"):
            key.select_option("")
            page.get_by_test_id("repos-url-input").fill(url)
            expect(submit).to_be_disabled()
            expect(page.get_by_test_id("add-repos-blocker")).to_be_visible()
            key.select_option(label="key_one")
            expect(submit).to_be_enabled()

    def test_the_only_ssh_key_is_preselected(self, astro_server, db, page):
        _profile(db, "onekey_99")
        key_id = _ssh_key(db, "the_only_key")
        _open(page, astro_server, "onekey_99")
        page.get_by_test_id("add-repos-button").click()
        expect(page.get_by_test_id("repos-ssh-key-input")).to_have_value(str(key_id))

    def test_a_row_the_server_refuses_is_shown_with_its_reason_and_the_rest_is_added(
        self, astro_server, db, page
    ):
        pid = _profile(db, "race_99")
        _open(page, astro_server, "race_99")
        _paste_urls(page, [f"{HOST}/raced", f"{HOST}/fresh"])
        # Someone else adds a repository of the same name after the preview.
        _sql(db, "INSERT INTO repos (profile_id, url, branch, local_path) VALUES (%s, %s, %s, %s)",
             (pid, "https://git.example.com/other/raced", "99.0", "/nonexistent/raced"))
        page.get_by_test_id("add-repos-submit").click()

        results = page.get_by_test_id("add-repos-result")
        expect(results).to_have_count(2, timeout=8000)
        assert [r.get_attribute("data-status") for r in results.all()] == ["invalid", "added"]
        expect(results.first).to_contain_text("https://git.example.com/other/raced")
        _assert_no_message(page)
        page.get_by_test_id("add-repos-results-close").click()
        expect(page.get_by_test_id("repo-row")).to_have_count(2)

    def test_a_refusal_of_every_row_is_not_taken_for_a_success(self, astro_server, db, page):
        _profile(db, "none_99")
        _open(page, astro_server, "none_99")
        page.route("**/api/repos/profiles/*/repos", lambda route: route.fulfill(
            json={"ok": True, "added": 0, "skipped": 1, "results": [{
                "url": f"{HOST}/x", "branch": "99.0", "status": "invalid", "repo_id": None,
                "clone_status": None, "error": "the reason"}]}))
        started = []
        page.on("request", lambda r: started.append(r.url) if r.url.endswith("/index") else None)
        _paste_urls(page, [f"{HOST}/x"])
        page.get_by_test_id("add-repos-submit-index").click()
        expect(page.get_by_test_id("add-repos-result")).to_contain_text("the reason", timeout=8000)
        expect(page.get_by_test_id("add-repos-results-close")).to_be_enabled()
        _assert_no_message(page)
        assert started == []

    def test_a_name_is_used_once_per_profile_and_the_preview_says_by_whom(
        self, astro_server, db, page
    ):
        pid = _profile(db, "names_99")
        _repo(db, pid, "addons", branch="98.0")
        _open(page, astro_server, "names_99")
        first, second = "https://git.example.com/one/tools", "https://git.example.com/two/tools"
        _paste_urls(page, [f"{HOST}/addons", first, second])
        rows = page.get_by_test_id("add-repos-preview-row")
        expect(rows).to_have_count(3)
        assert [r.get_attribute("data-state") for r in rows.all()] == [
            "name_taken", "new", "name_taken"]
        expect(rows.nth(0)).to_contain_text("98.0")  # the branch it is held at
        expect(rows.nth(2)).to_contain_text(first)

        rows.nth(1).get_by_role("checkbox").uncheck()
        expect(rows.nth(2)).to_have_attribute("data-state", "new")
        page.get_by_test_id("add-repos-submit").click()
        expect(page.get_by_test_id("add-repos-dialog")).to_have_count(0, timeout=8000)
        assert _sql(db, "SELECT url FROM repos WHERE profile_id = %s ORDER BY id DESC LIMIT 1",
                    (pid,)) == second

    def test_a_long_url_in_the_preview_never_breaks_inside_a_word(
        self, astro_server, db, page
    ):
        pid = _profile(db, "wrap_99")
        _repo(db, pid, "internationalisation-addons")
        page.set_viewport_size({"width": 1280, "height": 800})
        _open(page, astro_server, "wrap_99")
        _paste_urls(page, [
            "https://git.example.com/organisation/customisations.git",
            "https://git.example.com/other/internationalisation-addons.git",
        ])
        rows = page.get_by_test_id("add-repos-preview-row")
        expect(rows.nth(1)).to_have_attribute("data-state", "name_taken")
        assert _broken_words(page, "[data-testid=add-repos-preview-row]") == []

    def test_the_preview_refuses_the_urls_the_server_refuses(self, astro_server, db, page):
        from src.git_utils import repo_url_problem

        urls = [
            "https://git.example.com/a/u1", "http://git.example.com/a/u2.git",
            "https://bot@git.example.com/a/u3", "ssh://git.example.com/a/u4",
            "ssh://git@git.example.com:2222/a/u5", "git@git.example.com:a/u6.git",
            "git@git.example.com:u7", "git@[2001:db8::1]:a/u8",
            "file:///srv/u9", "/srv/u10", "a/u11", "ftp://git.example.com/a/u12",
            "HTTPS://git.example.com/a/u13", "other@git.example.com:a/u14",
            "https://git.example.com", "https://git.example.com/", "https://git.example.com/a/..",
            "https://git.example.com/a/.git", "git@git.example.com:", "https:///a/u20",
            "git clone https://git.example.com/a/u21",
        ]
        _profile(db, "urls_99")
        _open(page, astro_server, "urls_99")
        _paste_urls(page, urls)
        rows = page.get_by_test_id("add-repos-preview-row")
        expect(rows).to_have_count(len(urls))
        refused = {u for u, r in zip(urls, rows.all(), strict=True)
                   if r.get_attribute("data-state") == "invalid"}
        assert refused == {u for u in urls if repo_url_problem(u)}

    @pytest.mark.parametrize(("status", "body", "shown"), [
        (403, {"detail": "outside your tenant scope"}, "outside your tenant scope"),
        (422, {"detail": [{"loc": ["body", "repos"], "msg": "too many rows"}]}, "too many rows"),
        (400, {"error": "SSH key 7 does not exist"}, "SSH key 7 does not exist"),
    ])
    def test_a_refused_request_says_why_and_keeps_what_was_typed(
        self, astro_server, db, page, status, body, shown
    ):
        _profile(db, "refused_99")
        _open(page, astro_server, "refused_99")
        page.route("**/api/repos/profiles/*/repos",
                   lambda route: route.fulfill(status=status, json=body))
        _paste_urls(page, [f"{HOST}/x"])
        page.get_by_test_id("add-repos-submit").click()
        expect(page.get_by_test_id("add-repos-dialog-error")).to_contain_text(shown, timeout=8000)
        expect(page.get_by_test_id("repos-url-input")).to_have_value(f"{HOST}/x")

    def test_add_and_index_starts_one_index_run_of_the_profile(self, astro_server, db, page):
        pid = _profile(db, "both_99")
        _open(page, astro_server, "both_99")
        _paste_urls(page, [f"{HOST}/one", f"{HOST}/two"])
        started = []
        page.on("request", lambda r: started.append(r.url) if r.url.endswith("/index") else None)
        with page.expect_response(re.compile(rf"/profiles/{pid}/index$")) as answer:
            page.get_by_test_id("add-repos-submit-index").click()
        assert answer.value.ok
        expect(page.get_by_test_id("add-repos-dialog")).to_have_count(0, timeout=8000)
        assert len(started) == 1
        assert _sql(db, "SELECT count(*) FROM indexer_jobs WHERE profile_name = 'both_99'") == 1


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------

class TestIndexing:
    def test_a_profile_has_one_index_action_whatever_its_repositories(
        self, astro_server, db, page
    ):
        pid = _profile(db, "three_99")
        for name in ("a", "b", "c"):
            _repo(db, pid, name)
        _open(page, astro_server, "three_99")
        expect(page.get_by_test_id("repo-row")).to_have_count(3)
        expect(page.get_by_role("button", name="Index profile")).to_have_count(1)

    def test_the_index_options_reach_the_run(self, astro_server, db, page):
        pid = _profile(db, "opts_99")
        _repo(db, pid, "opts")
        _open(page, astro_server, "opts_99")
        page.get_by_test_id("index-profile-options").click()
        page.get_by_test_id("index-profile-full-checkbox").check()
        page.get_by_test_id("index-profile-no-embed-checkbox").check()
        page.get_by_test_id("index-profile-max-workers").fill("3")
        page.route(f"**/api/repos/profiles/{pid}/index", lambda route: route.fulfill(
            json={"ok": True, "job_id": None, "message": "started"}))
        with page.expect_request(f"**/api/repos/profiles/{pid}/index") as sent:
            page.get_by_test_id("index-profile-start").click()
        assert json.loads(sent.value.post_data) == {
            "full": "1", "no_embed": "1", "max_workers": "3"}

    def test_no_index_run_starts_while_a_clone_is_in_progress(
        self, astro_server, db, page, tmp_path
    ):
        rid = _repo(db, _profile(db, "busy_99"), "busy", indexed=True, checkout=tmp_path)
        started = []
        page.on("request", lambda r: started.append(r.url)
                if re.search(r"/(index|index-all|reset-embed)$", r.url) else None)
        with _git_operation(db, rid):
            _open(page, astro_server, "busy_99")
            _expect_checkout(page, rid, "cloning")
            expect(page.get_by_test_id("banner-cloning")).to_be_visible()
            expect(page.get_by_test_id("index-profile-button")).to_have_count(0)
            _paste_urls(page, [f"{HOST}/more"])
            expect(page.get_by_test_id("add-repos-submit")).to_be_enabled()
            expect(page.get_by_test_id("add-repos-submit-index")).to_be_disabled()
            page.keyboard.press("Escape")
            page.get_by_test_id("index-all-button").click()
            page.get_by_test_id("index-all-start").click()
            expect(page.get_by_test_id("index-all-dialog-error")).to_contain_text("busy_99")
            page.keyboard.press("Escape")
            _menu(page, f"repo-menu-{rid}", f"reset-embed-button-{rid}")
            page.get_by_test_id("reset-embed-dialog-confirm").click()
            expect(page.get_by_test_id("reset-embed-dialog-error")).to_be_visible()
            page.keyboard.press("Escape")
            assert started == []

        expect(page.get_by_test_id("index-profile-button")).to_be_visible(timeout=LIVE_TIMEOUT)
        _expect_checkout(page, rid, "present")
        expect(page.get_by_test_id("banner-cloning")).to_have_count(0)
        _assert_not_reloaded(page)

    def test_a_run_the_server_refuses_is_told_with_its_reason(
        self, astro_server, db, page, tmp_path
    ):
        """The page was opened before the clone started, so it still offers the run."""
        rid = _repo(db, _profile(db, "late_99"), "late", checkout=tmp_path)
        _open(page, astro_server, "late_99")
        with _git_operation(db, rid):
            page.get_by_test_id("index-profile-button").click()
            expect(page.get_by_test_id("flash-banner")).to_contain_text(
                f"{HOST}/late", timeout=8000)
            expect(page.get_by_test_id("banner-cloning")).to_be_visible(timeout=8000)
        assert _sql(db, "SELECT count(*) FROM indexer_jobs") == 0

    def test_a_clone_that_died_blocks_nothing_and_keeps_nothing_refreshing(
        self, astro_server, db, page
    ):
        pid = _profile(db, "died_99")
        rid = _repo(db, pid, "died", clone_status="pending")
        asked = []
        _open(page, astro_server, "died_99")
        _expect_checkout(page, rid, "missing")
        expect(page.get_by_test_id("banner-cloning")).to_have_count(0)
        expect(page.get_by_test_id("index-profile-button")).to_be_visible()
        page.wait_for_timeout(500)
        page.on("request", lambda r: asked.append(r.url) if "/api/" in r.url else None)
        page.wait_for_timeout(9000)
        assert asked == []

        page.route("**/api/repos/index-all", lambda route: route.fulfill(
            json={"ok": True, "job_id": 1}))
        page.get_by_test_id("index-all-button").click()
        with page.expect_request("**/api/repos/index-all"):
            page.get_by_test_id("index-all-start").click()

    def test_the_fetch_of_an_index_run_is_not_shown_as_a_clone(
        self, astro_server, db, page, tmp_path
    ):
        rid = _repo(db, _profile(db, "fetch_99"), "fetch", indexed=True, checkout=tmp_path)
        with _run_outside_the_web_ui(db, "fetch_99"):
            _open(page, astro_server, "fetch_99")
            _expect_checkout(page, rid, "present")
            with _git_operation(db, rid):
                # The server does report it, and the page asked at least once since.
                with page.expect_response(
                    lambda r: r.url.endswith("/api/repos/profiles")
                    and '"cloning"' in r.text(), timeout=LIVE_TIMEOUT,
                ):
                    pass
                page.wait_for_timeout(500)
                _expect_checkout(page, rid, "present", timeout=100)
                _expect_banner(page, "indexing")
                expect(page.get_by_test_id("banner-cloning")).to_have_count(0)

    def test_no_index_run_starts_before_the_started_clones_have_reported(
        self, astro_server, db, page
    ):
        pid = _profile(db, "eager_99")
        _repo(db, pid, "eager")
        _open(page, astro_server, "eager_99")
        # The clone was started; its process does not hold the repository yet.
        page.route("**/api/repos/profiles/*/clone-all", lambda route: route.fulfill(
            json={"ok": True, "total": 1, "spawned": 1}))
        _menu(page, "profile-menu", "clone-all-button")
        expect(page.get_by_test_id(f"clone-all-status-{pid}")).to_be_visible()
        expect(page.get_by_test_id("index-profile-button")).to_have_count(0)
        page.get_by_test_id("index-all-button").click()
        page.get_by_test_id("index-all-start").click()
        expect(page.get_by_test_id("index-all-dialog-error")).to_contain_text("eager_99")

    def test_the_page_says_that_indexing_clones_what_is_not_cloned(
        self, astro_server, db, page, tmp_path
    ):
        """Only for what the run does clone: not for a repository registered by
        path, nor for one whose files are gone, which only a person can bring back."""
        expected = {
            "missing": (_repo(db, _profile(db, "missing_99"), "a"), True),
            "present": (_repo(db, _profile(db, "present_99"), "b", indexed=True,
                              checkout=tmp_path), False),
            "unavailable": (_repo(db, _profile(db, "unavailable_99"), "c", indexed=True,
                                  clone_status="cloned"), False),
        }
        _open(page, astro_server)
        for state, (rid, cloned_by_the_run) in expected.items():
            _profile_row(page, f"{state}_99").click()
            _expect_checkout(page, rid, state)
            expect(page.get_by_test_id("index-profile-button")).to_be_visible()
            count = 1 if cloned_by_the_run else 0
            expect(page.get_by_test_id("banner-index-clones")).to_have_count(count)
            page.get_by_test_id("profile-menu").click()
            clone_all = page.get_by_test_id("clone-all-button")
            if cloned_by_the_run:
                expect(clone_all).to_be_enabled()
            else:
                expect(clone_all).to_be_disabled()
            page.keyboard.press("Escape")

        expect(page.get_by_test_id("banner-checkout-gone")).to_be_visible()
        rid = expected["unavailable"][0]
        page.get_by_test_id(f"repo-toggle-{rid}").click()
        expect(page.get_by_test_id(f"repo-checkout-gone-{rid}")).to_be_visible()

    def test_a_run_that_fails_is_told_with_its_job(self, astro_server, db, page):
        """The test server has no graph database, so the real job ends in an error."""
        _repo(db, _profile(db, "fails_99"), "fails")
        _open(page, astro_server, "fails_99")
        page.get_by_test_id("index-profile-button").click()
        failed = page.get_by_test_id("banner-job-failed")
        expect(failed).to_be_visible(timeout=30000)
        expect(failed.get_by_test_id("banner-job-link")).to_have_attribute(
            "href", re.compile(r"/admin/operations#job-\d+$"))
        _expect_banner(page, "needs_indexing")
        _assert_not_reloaded(page)

    def test_a_run_that_needs_attention_is_told_with_its_job_and_reason(
        self, astro_server, db, page, tmp_path
    ):
        """The profile is indexed, yet its banner looks different from a clean
        one and says what to look at."""
        _repo(db, _profile(db, "clean_99"), "clean", indexed=True, checkout=tmp_path)
        _repo(db, _profile(db, "noted_99"), "noted", indexed=True, checkout=tmp_path)
        job = _sql(db, "INSERT INTO indexer_jobs (profile_name, status, error_msg, finished_at)"
                       " VALUES ('noted_99', 'attention', 'undecidable: 99.0: shared_mod', now())"
                       " RETURNING id")
        page.route("**/api/repos/profiles/*/index",
                   lambda route: route.fulfill(json={"ok": True, "job_id": job}))
        colour = "e => getComputedStyle(e).backgroundColor"
        _open(page, astro_server, "clean_99")
        _expect_banner(page, "indexed")
        clean = _banner(page).evaluate(colour)
        _profile_row(page, "noted_99").click()
        page.get_by_test_id("index-profile-button").click()

        noted = page.get_by_test_id("banner-job-attention")
        expect(noted).to_contain_text("undecidable: 99.0: shared_mod")
        expect(noted.get_by_test_id("banner-job-link")).to_have_attribute(
            "href", f"/admin/operations#job-{job}")
        expect(page.get_by_test_id("banner-job-failed")).to_have_count(0)
        _expect_banner(page, "indexed")
        assert _banner(page).evaluate(colour) != clean

    def test_a_run_started_elsewhere_is_shown_and_its_end_too_without_a_reload(
        self, astro_server, db, page, tmp_path
    ):
        pid = _profile(db, "nightly_99")
        rid = _repo(db, pid, "nightly", checkout=tmp_path)
        with _run_outside_the_web_ui(db, "nightly_99"):
            _open(page, astro_server, "nightly_99")
            _expect_banner(page, "indexing")
            expect(page.get_by_test_id("index-profile-button")).to_have_count(0)
            expect(page.get_by_test_id(f"repo-index-status-{rid}")).to_have_attribute(
                "data-state", "indexing")
            _sql(db, "UPDATE repos SET status = 'indexed', last_indexed_at = now() WHERE id = %s",
                 (rid,))
        _expect_banner(page, "indexed", timeout=LIVE_TIMEOUT)
        _assert_not_reloaded(page)

    def test_the_page_stops_asking_once_nothing_is_in_progress(
        self, astro_server, db, page, tmp_path
    ):
        rid = _repo(db, _profile(db, "calm_99"), "calm", checkout=tmp_path)
        with _git_operation(db, rid):
            _open(page, astro_server, "calm_99")
            _expect_checkout(page, rid, "cloning")
        _expect_checkout(page, rid, "present", timeout=LIVE_TIMEOUT)
        asked = []
        page.on("request", lambda r: asked.append(r.url) if "/api/" in r.url else None)
        page.wait_for_timeout(9000)
        assert asked == []

    def test_an_indexed_repository_without_a_usable_module_is_not_shown_as_plain_indexed(
        self, astro_server, db, page
    ):
        pid = _profile(db, "hollow_99")
        rid = _repo(db, pid, "hollow", indexed=True, clone_status="cloned")
        _sql(db, "INSERT INTO module_presence (repo_id, repo_url, repo_basename, repo_branch,"
                 " profile_name, odoo_version, name, path, manifest_file, state, exclusion_reason,"
                 " first_seen_sha, first_seen_at, last_seen_sha, last_seen_at)"
                 " VALUES (%s, 'u', 'hollow', '99.0', 'hollow_99', '99.0', 'm', 'm',"
                 " '__manifest__.py', 'excluded', 'installable_false', 'a', now(), 'a', now())",
             (rid,))
        _open(page, astro_server, "hollow_99")
        cell = page.get_by_test_id(f"repo-index-status-{rid}")
        expect(cell).to_have_attribute("data-state", "indexed")
        expect(cell).to_have_attribute("data-empty", "true")
        expect(page.get_by_test_id(f"repo-modules-{rid}")).to_have_text(re.compile(r"0\s*/\s*1"))

    def test_a_past_job_of_the_profile_is_not_the_state_of_a_repository(
        self, astro_server, db, page
    ):
        rid = _repo(db, _profile(db, "past_99"), "past")
        _sql(db, "INSERT INTO indexer_jobs (profile_name, status, error_msg)"
                 " VALUES ('past_99', 'error', 'old failure')")
        _open(page, astro_server, "past_99")
        expect(page.get_by_test_id(f"repo-index-status-{rid}")).to_have_attribute(
            "data-state", "not_indexed")
        expect(page.get_by_test_id("profile-detail")).not_to_contain_text("old failure")

    def test_index_all_starts_with_the_chosen_options(self, astro_server, db, page):
        _repo(db, _profile(db, "all_99"), "all")
        _open(page, astro_server)
        page.route("**/api/repos/index-all", lambda route: route.fulfill(
            json={"ok": True, "job_id": 1}))
        page.get_by_test_id("index-all-button").click()
        page.get_by_test_id("index-all-profile-workers").fill("2")
        page.get_by_test_id("index-all-max-workers").fill("4")
        page.get_by_test_id("index-all-full-checkbox").check()
        with page.expect_request("**/api/repos/index-all") as sent:
            page.get_by_test_id("index-all-start").click()
        assert json.loads(sent.value.post_data) == {
            "full": "1", "max_workers": "4", "profile_workers": "2"}
        expect(page.get_by_test_id("flash-banner")).to_be_visible()

    @pytest.mark.parametrize(("counts", "badge"), [({"99.0": 0}, 1), ({}, 0)])
    def test_the_core_badge_reports_zero_and_claims_nothing_when_unknown(
        self, astro_server, db, page, counts, badge
    ):
        _repo(db, _profile(db, "zero_99"), "zero")
        page.route("**/core-symbol-counts", lambda route: route.fulfill(json={"counts": counts}))
        with page.expect_response("**/core-symbol-counts"):
            _open(page, astro_server, "zero_99")
        expect(page.get_by_test_id("core-index-badge")).to_have_count(badge)
        if badge:
            expect(page.get_by_test_id("core-index-badge")).to_contain_text("not indexed")

    def test_the_core_symbol_count_is_asked_once_for_the_selected_profile(
        self, astro_server, db, page
    ):
        pid = _profile(db, "core_99")
        for name in ("a", "b", "c"):
            _repo(db, pid, name)
        asked = []
        page.on("request", lambda r: asked.append(r.url) if "core-symbol-counts" in r.url else None)
        page.route("**/core-symbol-counts", lambda route: route.fulfill(
            json={"counts": {"99.0": 1234}}))
        _open(page, astro_server, "core_99")
        expect(page.get_by_test_id("core-index-badge")).to_contain_text("1,234")
        assert len(asked) == 1


# ---------------------------------------------------------------------------
# One repository
# ---------------------------------------------------------------------------

class TestRepository:
    def test_removing_one_repository_leaves_the_others(self, astro_server, db, page):
        pid = _profile(db, "two_99")
        gone, stays = _repo(db, pid, "gone"), _repo(db, pid, "stays")
        _open(page, astro_server, "two_99")
        _menu(page, f"repo-menu-{gone}", f"delete-repo-button-{gone}")
        expect(page.get_by_test_id("delete-repo-dialog")).to_contain_text(f"{HOST}/gone")
        page.get_by_test_id("delete-repo-dialog-confirm").click()

        expect(page.get_by_test_id("repo-row")).to_have_count(1, timeout=LIVE_TIMEOUT)
        assert _sql(db, "SELECT id FROM repos") == stays
        _assert_not_reloaded(page)

    def test_an_edited_branch_is_saved_and_shown(self, astro_server, db, page):
        rid = _repo(db, _profile(db, "edit_99"), "edit")
        _open(page, astro_server, "edit_99")
        _menu(page, f"repo-menu-{rid}", f"edit-repo-button-{rid}")
        page.get_by_test_id(f"edit-repo-branch-{rid}").fill("99.0-fixes")
        page.get_by_test_id(f"edit-repo-submit-{rid}").click()
        expect(page.get_by_test_id("repo-row")).to_contain_text("99.0-fixes", timeout=8000)
        assert _sql(db, "SELECT branch FROM repos WHERE id = %s", (rid,)) == "99.0-fixes"

    def test_a_long_name_never_breaks_inside_a_word(self, astro_server, db, page):
        pid = _profile(db, "long_99")
        for name in ("erp-enterprise", "internationalisation_customisations"):
            _repo(db, pid, name, indexed=True, clone_status="cloned")
        page.set_viewport_size({"width": 1280, "height": 800})
        _open(page, astro_server, "long_99")
        assert _broken_words(page, "[data-testid^=repo-toggle-]") == []

    def test_the_detail_holds_the_full_url_and_the_server_path(
        self, astro_server, db, page, tmp_path
    ):
        rid = _repo(db, _profile(db, "detail_99"), "detail", checkout=tmp_path)
        _open(page, astro_server, "detail_99")
        expect(page.get_by_test_id(f"repo-local-path-{rid}")).to_have_count(0)
        page.get_by_test_id(f"repo-toggle-{rid}").click()
        expect(page.get_by_test_id(f"repo-detail-{rid}")).to_contain_text(f"{HOST}/detail")
        expect(page.get_by_test_id(f"repo-local-path-{rid}")).to_have_text(str(tmp_path))

    def test_the_clone_log_is_reachable_for_a_failed_clone(self, astro_server, db, page):
        rid = _repo(db, _profile(db, "log_99"), "log", clone_status="error")
        page.route(f"**/api/repos/repos/{rid}/clone-status", lambda route: route.fulfill(
            json={"log": {"path": "/logs/x.log", "tail": "fatal: no access", "truncated": False}}))
        _open(page, astro_server, "log_99")
        _menu(page, f"repo-menu-{rid}", f"repo-clone-log-button-{rid}")
        expect(page.get_by_test_id(f"repo-clone-log-{rid}")).to_contain_text("fatal: no access")

    def test_re_embed_is_offered_only_for_an_indexed_repository(self, astro_server, db, page):
        pid = _profile(db, "embed_99")
        never, indexed = _repo(db, pid, "never"), _repo(db, pid, "indexed", indexed=True)
        _open(page, astro_server, "embed_99")
        page.get_by_test_id(f"repo-menu-{never}").click()
        expect(page.get_by_test_id(f"edit-repo-button-{never}")).to_be_visible()
        expect(page.get_by_test_id(f"reset-embed-button-{never}")).to_have_count(0)
        page.keyboard.press("Escape")

        _menu(page, f"repo-menu-{indexed}", f"reset-embed-button-{indexed}")
        with page.expect_response(f"**/api/repos/repos/{indexed}/reset-embed") as answer:
            page.get_by_test_id("reset-embed-dialog-confirm").click()
        assert answer.value.ok
        assert _sql(db, "SELECT head_sha FROM repos WHERE id = %s", (indexed,)) is None

    def test_clone_all_pending_shows_its_result(self, astro_server, db, page, tmp_path):
        """The page counts the clones that finished, as the rows report them."""
        pid = _profile(db, "clone_99")
        rid = _repo(db, pid, "clone")
        _open(page, astro_server, "clone_99")
        page.route("**/api/repos/profiles/*/clone-all", lambda route: route.fulfill(
            json={"ok": True, "total": 1, "spawned": 1}))
        _menu(page, "profile-menu", "clone-all-button")
        # What the started clone leaves on the row when it is done.
        _sql(db, "UPDATE repos SET local_path = %s, clone_status = 'cloned' WHERE id = %s",
             (str(tmp_path), rid))
        expect(page.get_by_test_id(f"clone-all-status-{pid}")).to_contain_text(
            "1 of 1", timeout=8000)
        expect(page.get_by_test_id(f"repo-clone-status-{rid}")).to_have_attribute(
            "data-state", "present")


# ---------------------------------------------------------------------------
# Keyboard and small screens
# ---------------------------------------------------------------------------

class TestAccess:
    def test_a_dialog_keeps_the_focus_and_escape_returns_it(self, astro_server, db, page):
        _profile(db, "focus_99")
        _open(page, astro_server, "focus_99")
        opener = page.get_by_test_id("new-profile-button")
        opener.focus()
        page.keyboard.press("Enter")
        dialog = page.get_by_test_id("add-profile-form")
        expect(dialog).to_be_visible()
        for key in ["Tab"] * 12 + ["Shift+Tab"] * 12:
            page.keyboard.press(key)
            assert dialog.evaluate("d => d.contains(document.activeElement)"), key
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(opener).to_be_focused()

    def test_the_list_stands_above_the_profile_on_a_small_screen(self, astro_server, db, page):
        _repo(db, _profile(db, "small_99"), "small")
        page.set_viewport_size({"width": 700, "height": 900})
        _open(page, astro_server, "small_99")
        listing = page.get_by_test_id("profile-list").bounding_box()
        detail = page.get_by_test_id("profile-detail").bounding_box()
        assert listing["y"] + listing["height"] <= detail["y"]
        assert detail["x"] + detail["width"] <= 700
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390


# ---------------------------------------------------------------------------
# Operations page
# ---------------------------------------------------------------------------

class TestIndexCore:
    def test_index_core_form_visible(self, astro_server, clean_browser, page):
        """GET /admin/operations → index-core-form and fields visible."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("index-core-form")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("ops-index-core-source-input")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("ops-index-core-version-input")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("index-core-button")).to_be_visible(timeout=5000)

    def test_index_core_submit_valid_shows_flash(
        self, astro_server, clean_browser, page, tmp_path
    ):
        """Fill valid source + version → flash visible after submit."""
        _profile(clean_browser, "listed_17", version="17.0")  # the form lists registered versions
        with mock.patch("subprocess.Popen"):
            page.goto(f"{astro_server}{OPS_URL}")
            page.wait_for_load_state("load")
            page.get_by_test_id("ops-index-core-source-input").fill(str(tmp_path))
            page.get_by_test_id("ops-index-core-version-input").select_option("17.0")
            page.get_by_test_id("index-core-button").click()
            page.wait_for_load_state("load")

        expect(page.get_by_test_id("flash-banner")).to_be_visible(timeout=5000)

    def test_index_core_invalid_path_shows_flash(
        self, astro_server, clean_browser, page
    ):
        """Fill non-existent source path → flash or error element visible."""
        _profile(clean_browser, "listed_17", version="17.0")  # the form lists registered versions
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")
        page.get_by_test_id("ops-index-core-source-input").fill("/does/not/exist/odoo_17")
        page.get_by_test_id("ops-index-core-version-input").select_option("17.0")
        page.get_by_test_id("index-core-button").click()
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("flash-banner")).to_be_visible(timeout=5000)


class TestSeedPatterns:
    def test_seed_patterns_form_visible(self, astro_server, clean_browser, page):
        """GET /admin/operations → seed-patterns-form and fields visible."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("seed-patterns-form")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("ops-seed-patterns-version-input")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("ops-seed-force-input")).to_be_visible(timeout=5000)
        expect(page.get_by_test_id("seed-patterns-button")).to_be_visible(timeout=5000)

    def test_seed_patterns_submit_shows_flash(
        self, astro_server, clean_browser, page
    ):
        """Tick force checkbox, submit → flash banner visible."""
        with mock.patch("subprocess.Popen"):
            page.goto(f"{astro_server}{OPS_URL}")
            page.wait_for_load_state("load")
            page.get_by_test_id("ops-seed-force-input").check()
            page.get_by_test_id("seed-patterns-button").click()
            page.wait_for_load_state("load")

        expect(page.get_by_test_id("flash-banner")).to_be_visible(timeout=5000)

    def test_seed_patterns_with_version_shows_flash(
        self, astro_server, clean_browser, page
    ):
        """Fill version=17.0, submit → flash banner visible."""
        _profile(clean_browser, "listed_17", version="17.0")  # the form lists registered versions
        with mock.patch("subprocess.Popen"):
            page.goto(f"{astro_server}{OPS_URL}")
            page.wait_for_load_state("load")
            page.get_by_test_id("ops-seed-patterns-version-input").select_option("17.0")
            page.get_by_test_id("seed-patterns-button").click()
            page.wait_for_load_state("load")

        expect(page.get_by_test_id("flash-banner")).to_be_visible(timeout=5000)


class TestOperationsForms:
    def test_index_core_static_dir_input_visible(
        self, astro_server, clean_browser, page
    ):
        """GET /admin/operations → static-dir input is visible in index-core-form."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("ops-index-core-static-dir-input")).to_be_visible(timeout=5000)

    def test_seed_patterns_no_embed_input_visible(
        self, astro_server, clean_browser, page
    ):
        """GET /admin/operations → no-embed checkbox visible in seed-patterns-form."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("ops-seed-no-embed-input")).to_be_visible(timeout=5000)

    def test_active_job_container_hidden_by_default(
        self, astro_server, clean_browser, page
    ):
        """GET /admin/operations → active-job-container hidden when no active job."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        # hidden attribute means not visible
        expect(page.get_by_test_id("active-job-container")).not_to_be_visible(timeout=5000)

    def test_operations_empty_state_visible_when_no_jobs(
        self, astro_server, clean_browser, page
    ):
        """GET /admin/operations → operations-empty-state visible when no recent jobs."""
        page.goto(f"{astro_server}{OPS_URL}")
        page.wait_for_load_state("load")

        expect(page.get_by_test_id("operations-empty-state")).to_be_visible(timeout=5000)
