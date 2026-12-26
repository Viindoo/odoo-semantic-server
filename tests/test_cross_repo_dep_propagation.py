# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-repo dependency change propagation tests (M7 W14).

Tests cover:
- find_dependent_repos returns Neo4j repo identifiers of modules that
  DEPENDS_ON changed modules (excluding the source repo itself).
- reset_head_sha bulk-NULLs head_sha for a list of repo IDs.
- get_repo_ids_by_local_path_basenames maps basename strings to repo IDs.
- End-to-end: incremental run on repo A resets head_sha of repo B when
  B's module DEPENDS_ON a changed module from A.
- Repos without dependency edges are untouched.
- The repo being indexed does not reset its own head_sha.

Business intent: if module `base` in repo A changes its API signature,
the next indexer run on repo B (which depends on `base`) re-indexes B
automatically — without admin intervention. Repos that don't depend on
the changed module are untouched.
"""
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.neo4j

TEST_VERSION = "99.0"


def _scan_for(registry: dict, repo_path: str):
    """Scan truth (ADR-0056 F16) holding exactly *registry*'s modules.

    ``_index_repo`` reads its module set from ``build_registry_scan``, no longer
    from ``build_registry``; patching the latter left these end-to-end tests with
    an empty scan, so nothing was written and nothing propagated (two failed,
    three passed vacuously). The ledger is stubbed out (``_presence_store`` ->
    None) because these tests are about dependency propagation, not lifecycle.
    """
    from src.indexer.models import RegistryScan

    return RegistryScan(
        repo_path=repo_path, odoo_version=TEST_VERSION, branch=TEST_VERSION,
        modules=registry, excluded={}, shadowed={}, tracked_paths=None,
        finder_paths=frozenset(), untracked=frozenset(), missing=frozenset(),
        complete=True,
    )


# ---------------------------------------------------------------------------
# Helpers — Neo4j
# ---------------------------------------------------------------------------

def _create_module_with_dep(driver, module_name: str, repo: str, depends_on: str | None) -> None:
    """Seed a Module node and optionally a DEPENDS_ON edge to another module."""
    with driver.session() as session:
        session.run(
            """
            MERGE (m:Module {name: $name, odoo_version: $v})
            SET m.repo = $repo
            """,
            name=module_name, v=TEST_VERSION, repo=repo,
        )
        if depends_on:
            session.run(
                """
                MATCH (m:Module {name: $name, odoo_version: $v})
                MERGE (d:Module {name: $dep, odoo_version: $v})
                MERGE (m)-[:DEPENDS_ON]->(d)
                """,
                name=module_name, v=TEST_VERSION, dep=depends_on,
            )


def _get_repo_value(driver, module_name: str) -> str | None:
    """Return the m.repo value for a module node (or None if absent)."""
    with driver.session() as session:
        row = session.run(
            "MATCH (m:Module {name: $name, odoo_version: $v}) RETURN m.repo AS repo",
            name=module_name, v=TEST_VERSION,
        ).single()
    return row["repo"] if row else None


# ---------------------------------------------------------------------------
# Tests for find_dependent_repos (Neo4j query only)
# ---------------------------------------------------------------------------

class TestFindDependentRepos:
    """Unit tests for cross_repo.find_dependent_repos."""

    def test_returns_dependent_repo(self, clean_neo4j):
        """Repo B's module depends on base from repo A → B is returned."""
        from src.indexer.cross_repo import find_dependent_repos

        driver = clean_neo4j

        # Repo A provides 'base'
        _create_module_with_dep(driver, "base", repo="repo_a", depends_on=None)
        # Repo B provides 'mymod' which depends on 'base'
        _create_module_with_dep(driver, "mymod", repo="repo_b", depends_on="base")

        result = find_dependent_repos(driver, TEST_VERSION, {"base"})
        assert "repo_b" in result, (
            f"Expected repo_b in result; got: {result}"
        )

    def test_excludes_repo_owning_changed_module(self, clean_neo4j):
        """Repo A owns 'base' (the changed module) — must NOT appear in result."""
        from src.indexer.cross_repo import find_dependent_repos

        driver = clean_neo4j

        _create_module_with_dep(driver, "base", repo="repo_a", depends_on=None)
        _create_module_with_dep(driver, "mymod", repo="repo_b", depends_on="base")

        result = find_dependent_repos(driver, TEST_VERSION, {"base"})
        assert "repo_a" not in result, (
            f"repo_a owns a changed module — must be excluded from result; got: {result}"
        )

    def test_skips_unrelated_repo(self, clean_neo4j):
        """Repo C's module has no DEPENDS_ON to base → not returned."""
        from src.indexer.cross_repo import find_dependent_repos

        driver = clean_neo4j

        _create_module_with_dep(driver, "base", repo="repo_a", depends_on=None)
        _create_module_with_dep(driver, "unrelated", repo="repo_c", depends_on=None)

        result = find_dependent_repos(driver, TEST_VERSION, {"base"})
        assert "repo_c" not in result, (
            f"repo_c has no DEPENDS_ON to base — must not appear; got: {result}"
        )

    def test_empty_changed_names_returns_empty(self, clean_neo4j):
        """Empty changed_module_names → empty result (no query needed)."""
        from src.indexer.cross_repo import find_dependent_repos

        driver = clean_neo4j
        result = find_dependent_repos(driver, TEST_VERSION, set())
        assert result == []

    def test_multiple_dependents(self, clean_neo4j):
        """Multiple repos depending on same changed module → all returned."""
        from src.indexer.cross_repo import find_dependent_repos

        driver = clean_neo4j

        _create_module_with_dep(driver, "base", repo="repo_a", depends_on=None)
        _create_module_with_dep(driver, "modx", repo="repo_x", depends_on="base")
        _create_module_with_dep(driver, "mody", repo="repo_y", depends_on="base")

        result = find_dependent_repos(driver, TEST_VERSION, {"base"})
        assert "repo_x" in result, f"repo_x should be in result; got: {result}"
        assert "repo_y" in result, f"repo_y should be in result; got: {result}"


# ---------------------------------------------------------------------------
# find_dependent_modules: the transitive DEPENDS_ON walk (ADR-0007 W14 note 3)
# ---------------------------------------------------------------------------

class TestFindDependentModules:
    """The real Cypher of ``cross_repo.find_dependent_modules`` (one flat query
    per hop): every module depending on a changed module, directly or through
    other modules, in any repo, at the same version; a cycle ends."""

    def test_a_transitive_chain_across_three_repos_is_found_with_its_depth(
        self, clean_neo4j,
    ):
        from src.indexer.cross_repo import find_dependent_modules

        driver = clean_neo4j
        _create_module_with_dep(driver, "chain_base", repo="repo_a", depends_on=None)
        _create_module_with_dep(driver, "chain_mid", repo="repo_b", depends_on="chain_base")
        _create_module_with_dep(driver, "chain_top", repo="repo_c", depends_on="chain_mid")
        _create_module_with_dep(driver, "chain_other", repo="repo_c", depends_on=None)

        found = find_dependent_modules(driver, TEST_VERSION, {"chain_base"})

        assert found == {
            "chain_mid": ("repo_b", 1),
            "chain_top": ("repo_c", 2),
        }

    def test_a_dependency_cycle_ends_and_a_changed_module_is_not_its_own_dependent(
        self, clean_neo4j,
    ):
        from src.indexer.cross_repo import find_dependent_modules

        driver = clean_neo4j
        _create_module_with_dep(driver, "cyc_a", repo="repo_a", depends_on=None)
        _create_module_with_dep(driver, "cyc_b", repo="repo_b", depends_on="cyc_a")
        _create_module_with_dep(driver, "cyc_c", repo="repo_c", depends_on="cyc_b")
        # Close the cycle: cyc_a depends on cyc_c.
        _create_module_with_dep(driver, "cyc_a", repo="repo_a", depends_on="cyc_c")

        found = find_dependent_modules(driver, TEST_VERSION, {"cyc_a"})

        assert found == {"cyc_b": ("repo_b", 1), "cyc_c": ("repo_c", 2)}

    def test_a_dependent_at_another_version_is_not_found(self, clean_neo4j):
        from src.indexer.cross_repo import find_dependent_modules

        driver = clean_neo4j
        other = "98.0"
        _create_module_with_dep(driver, "ver_base", repo="repo_a", depends_on=None)
        try:
            with driver.session() as session:
                session.run(
                    """
                    MERGE (b:Module {name: 'ver_base', odoo_version: $other})
                    MERGE (d:Module {name: 'ver_dependent', odoo_version: $other})
                    SET d.repo = 'repo_b'
                    MERGE (d)-[:DEPENDS_ON]->(b)
                    """,
                    other=other,
                )
            found = find_dependent_modules(driver, TEST_VERSION, {"ver_base"})
        finally:
            with driver.session() as session:
                session.run(
                    "MATCH (m:Module {odoo_version: $other}) "
                    "WHERE m.name IN ['ver_base', 'ver_dependent'] DETACH DELETE m",
                    other=other,
                )

        assert found == {}


# ---------------------------------------------------------------------------
# Tests for reset_head_sha + get_repo_ids_by_local_path_basenames (PG only)
# ---------------------------------------------------------------------------

class TestResetHeadSha:
    """Unit tests for repo_registry.reset_head_sha."""

    def test_nulls_head_sha_for_given_ids(self, pg_conn):
        """reset_head_sha(conn, [id]) sets head_sha to NULL."""
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store

        run_migrations(pg_conn)

        profile_id = repo_store().add_profile("_reset_test_profile", TEST_VERSION, shared=True)
        repo_id = repo_store().add_repo(
            profile_id,
            url="file://reset-test",
            branch=TEST_VERSION,
            local_path="/tmp/reset_test_repo_a",
        )
        # Set head_sha to something non-null
        repo_store().update_repo_head_sha(repo_id, "deadbeef01")

        n = repo_store().reset_head_sha([repo_id])
        assert n == 1, f"Expected 1 row updated, got {n}"
        assert repo_store().get_repo_head_sha(repo_id) is None, (
            "head_sha should be NULL after reset_head_sha"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = %s", (repo_id,))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_empty_list_returns_zero(self, pg_conn):
        """reset_head_sha with empty list is a no-op returning 0."""
        from src.db.pg import repo_store

        n = repo_store().reset_head_sha([])
        assert n == 0

    def test_bulk_reset_multiple_repos(self, pg_conn):
        """reset_head_sha resets multiple repos in one UPDATE."""
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store

        run_migrations(pg_conn)

        profile_id = repo_store().add_profile("_bulk_reset_profile", TEST_VERSION, shared=True)
        id_b = repo_store().add_repo(
            profile_id,
            url="file://bulk-b",
            branch=TEST_VERSION,
            local_path="/tmp/bulk_test_repo_b",
        )
        id_c = repo_store().add_repo(
            profile_id,
            url="file://bulk-c",
            branch=TEST_VERSION,
            local_path="/tmp/bulk_test_repo_c",
        )
        repo_store().update_repo_head_sha(id_b, "aaaa1111")
        repo_store().update_repo_head_sha(id_c, "bbbb2222")

        n = repo_store().reset_head_sha([id_b, id_c])
        assert n == 2, f"Expected 2 rows updated, got {n}"
        assert repo_store().get_repo_head_sha(id_b) is None
        assert repo_store().get_repo_head_sha(id_c) is None

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([id_b, id_c],))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))


class TestGetRepoIdsByBasename:
    """Unit tests for repo_registry.get_repo_ids_by_local_path_basenames."""

    def test_maps_basename_to_id(self, pg_conn):
        """Given a basename matching local_path, returns the correct repo ID."""
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store

        run_migrations(pg_conn)

        profile_id = repo_store().add_profile("_basename_test_profile", TEST_VERSION, shared=True)
        repo_id = repo_store().add_repo(
            profile_id,
            url="file://basename-test",
            branch=TEST_VERSION,
            local_path="/home/user/git/odoo_17.0",
        )

        result = repo_store().get_repo_ids_by_local_path_basenames(["odoo_17.0"], TEST_VERSION)
        assert repo_id in result, (
            f"Expected repo_id {repo_id} in result; got: {result}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = %s", (repo_id,))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_empty_list_returns_empty(self, pg_conn):
        """Empty basenames list → empty result without query error."""
        from src.db.pg import repo_store

        result = repo_store().get_repo_ids_by_local_path_basenames([], TEST_VERSION)
        assert result == []

    def test_different_version_same_basename_not_matched(self, pg_conn):
        """ADR-0007 W14 fix: same basename cloned at a DIFFERENT odoo_version is NOT returned.

        Business rule: the same repo (e.g. `tvtmaaddons`) is cloned once per
        version.  Cross-repo dep propagation is version-scoped, so a lookup for
        version X must return ONLY the version-X clone - never the same-basename
        clone at a different version.  This is the core regression the fix locks.
        """
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store

        run_migrations(pg_conn)

        other_version = "98.0"
        prof_target = repo_store().add_profile(
            "_ver_scope_target_profile", TEST_VERSION, shared=True,
        )
        prof_other = repo_store().add_profile(
            "_ver_scope_other_profile", other_version, shared=True,
        )
        # Same basename "sharedaddons" cloned under two versions.
        id_target = repo_store().add_repo(
            prof_target,
            url="file://ver-scope-target",
            branch=TEST_VERSION,
            local_path="/git/v99/sharedaddons",
        )
        id_other = repo_store().add_repo(
            prof_other,
            url="file://ver-scope-other",
            branch=other_version,
            local_path="/git/v98/sharedaddons",
        )

        result = repo_store().get_repo_ids_by_local_path_basenames(
            ["sharedaddons"], TEST_VERSION
        )
        assert id_target in result, (
            f"Expected target-version repo {id_target} in result; got: {result}"
        )
        assert id_other not in result, (
            f"Different-version clone {id_other} must NOT be returned "
            f"(cross-version scope leak); got: {result}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([id_target, id_other],))
            cur.execute("DELETE FROM profiles WHERE id = ANY(%s)", ([prof_target, prof_other],))

    def test_same_version_basename_collision_resets_both(self, pg_conn):
        """Safety-net: two repos same basename AT THE SAME version both get returned.

        The ADR-0007 W14 fix narrows ONLY the cross-VERSION over-reset. A genuine
        same-version basename collision (two repos whose local_path share the same
        final component within the same version's profiles) is still resolved to
        BOTH ids - the safe, over-eager default is preserved for this rare real case.
        """
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store

        run_migrations(pg_conn)

        profile_id = repo_store().add_profile("_collision_test_profile", TEST_VERSION, shared=True)
        id_a = repo_store().add_repo(
            profile_id,
            url="file://collision-a",
            branch=TEST_VERSION,
            local_path="/srv/odoo",
        )
        id_b = repo_store().add_repo(
            profile_id,
            url="file://collision-b",
            branch=TEST_VERSION,
            local_path="/home/a/odoo",
        )

        # Both have basename "odoo" at the SAME version, both returned.
        result = repo_store().get_repo_ids_by_local_path_basenames(["odoo"], TEST_VERSION)
        assert id_a in result, (
            f"Expected id_a ({id_a}) in collision result; got: {result}"
        )
        assert id_b in result, (
            f"Expected id_b ({id_b}) in collision result; got: {result}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([id_a, id_b],))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))


# ---------------------------------------------------------------------------
# End-to-end: _index_repo propagation via mock
# ---------------------------------------------------------------------------

class TestDepPropagationEndToEnd:
    """End-to-end propagation tests using _index_repo with mocked subsystems."""

    def _make_writer(self) -> MagicMock:
        w = MagicMock()
        w.setup_indexes.return_value = None
        w.write_results.return_value = None
        w.write_view_results.return_value = None
        w.write_js_graph_results.return_value = None
        # ADR-0056 B6: gc_stale_modules was replaced by the retirement cascade.
        w.orphan_module_names.return_value = []
        w.retire_modules.return_value = {
            "modules": 0, "children": 0, "by_label": {}, "retired": [], "skipped_recent": [],
        }
        # driver is used by find_dependent_repos
        w.driver = MagicMock()
        return w

    def _make_repo_dict(self, repo_id: int, local_path: str) -> dict:
        from src.db.pg import repo_store

        return {
            "id": repo_id,
            "local_path": local_path,
            "odoo_version": TEST_VERSION,
            "url": repo_store().get_repo_by_id(repo_id)["url"],
        }

    def _make_module_info(self, name: str, path: str, repo_name: str) -> MagicMock:
        info = MagicMock()
        info.name = name
        info.odoo_version = TEST_VERSION
        info.path = path
        info.repo = repo_name
        info.depends = []
        return info

    def test_dep_propagation_resets_dependent_repo(
        self, clean_neo4j, pg_conn, tmp_path
    ):
        """Incremental run on repo A resets head_sha of repo B (B depends on A's module).

        Seed Neo4j: repo_a provides 'base', repo_b provides 'mymod' DEPENDS_ON 'base'.
        Seed PG: both repos have head_sha = 'deadbeef'.
        Simulate incremental run on repo_a with changed_module_names = {'base'}.
        Assert: repo_b.head_sha is NULL; repo_a.head_sha stays at new value.
        """
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store
        from src.indexer.pipeline import _index_repo

        driver = clean_neo4j
        run_migrations(pg_conn)

        # Seed Neo4j: base in repo_a, mymod in repo_b depends on base
        _create_module_with_dep(driver, "base", repo="repo_a_dir", depends_on=None)
        _create_module_with_dep(driver, "mymod", repo="repo_b_dir", depends_on="base")

        # Seed PG: two repos with head_sha set
        profile_id = repo_store().add_profile("_e2e_prop_profile", TEST_VERSION, shared=True)
        repo_a_path = str(tmp_path / "repo_a_dir")
        repo_b_path = str(tmp_path / "repo_b_dir")
        (tmp_path / "repo_a_dir").mkdir()
        (tmp_path / "repo_b_dir").mkdir()

        repo_a_id = repo_store().add_repo(
            profile_id,
            url="file://a",
            branch=TEST_VERSION,
            local_path=repo_a_path,
        )
        repo_b_id = repo_store().add_repo(
            profile_id,
            url="file://b",
            branch=TEST_VERSION,
            local_path=repo_b_path,
        )
        repo_store().update_repo_head_sha(repo_a_id, "deadbeef")
        repo_store().update_repo_head_sha(repo_b_id, "deadbeef")

        # Module info for 'base' (the changed module in repo_a)
        base_info = self._make_module_info("base", repo_a_path + "/base", "repo_a_dir")
        fake_registry = {TEST_VERSION: {"base": base_info}}

        writer = self._make_writer()
        # Wire driver to actual Neo4j so find_dependent_repos runs a real query
        writer.driver = driver

        repo_a = self._make_repo_dict(repo_a_id, repo_a_path)

        new_head = "cafebabe"

        with (
            patch(
                "src.indexer.pipeline.build_registry_scan",
                return_value=_scan_for(fake_registry, repo_a_path),
            ),
            patch("src.indexer.pipeline._presence_store", return_value=None),
            patch("src.indexer.pipeline._incremental.get_repo_head", return_value=new_head),
            patch("src.indexer.pipeline._incremental.is_ancestor", return_value=True),
            patch(
                "src.indexer.pipeline._incremental.compute_changed_module_paths",
                return_value={"base"},
            ),
            patch(
                "src.indexer.pipeline._incremental.filter_modules_by_changed",
                return_value={"base": base_info},
            ),
            patch("src.indexer.pipeline.topological_sort", return_value=["base"]),
            patch("src.indexer.pipeline.parser_python.parse_module", return_value=MagicMock(
                module=base_info, models=[],
            )),
            patch("src.indexer.pipeline.parser_xml.parse_module", return_value=MagicMock(views=[])),
            patch("src.indexer.pipeline.parser_qweb.parse_module", return_value=MagicMock(qweb=[])),
            patch("src.indexer.pipeline.parser_js.parse_module_graph", return_value=MagicMock(
                patches=[], components=[],
            )),
        ):
            _index_repo(repo_a, writer, pg_conn=pg_conn, full_reindex=False)

        # Positive control: the changed module really reached the writer, so the
        # propagation assertions below are not vacuous.
        assert writer.write_results.called, "precondition: 'base' must be re-written"

        # repo_b head_sha should be NULL (propagation reset it)
        repo_b_sha = repo_store().get_repo_head_sha(repo_b_id)
        assert repo_b_sha is None, (
            f"repo_b head_sha should be NULL after propagation; got: {repo_b_sha}"
        )

        # repo_a head_sha should be updated to new_head (not reset)
        repo_a_sha = repo_store().get_repo_head_sha(repo_a_id)
        assert repo_a_sha == new_head, (
            f"repo_a head_sha should be {new_head!r}; got: {repo_a_sha}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([repo_a_id, repo_b_id],))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_dep_propagation_skips_unrelated_repo(
        self, clean_neo4j, pg_conn, tmp_path
    ):
        """Repo C's module has no DEPENDS_ON to base → C's head_sha is unchanged."""
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store
        from src.indexer.pipeline import _index_repo

        driver = clean_neo4j
        run_migrations(pg_conn)

        # Seed Neo4j: base in repo_a, unrelated in repo_c (no DEPENDS_ON)
        _create_module_with_dep(driver, "base", repo="repo_a_dir2", depends_on=None)
        _create_module_with_dep(driver, "unrelated", repo="repo_c_dir", depends_on=None)

        profile_id = repo_store().add_profile("_e2e_skip_profile", TEST_VERSION, shared=True)
        repo_a_path = str(tmp_path / "repo_a_dir2")
        repo_c_path = str(tmp_path / "repo_c_dir")
        (tmp_path / "repo_a_dir2").mkdir()
        (tmp_path / "repo_c_dir").mkdir()

        repo_a_id = repo_store().add_repo(
            profile_id,
            url="file://a2",
            branch=TEST_VERSION,
            local_path=repo_a_path,
        )
        repo_c_id = repo_store().add_repo(
            profile_id,
            url="file://c",
            branch=TEST_VERSION,
            local_path=repo_c_path,
        )
        repo_store().update_repo_head_sha(repo_a_id, "deadbeef")
        repo_store().update_repo_head_sha(repo_c_id, "deadbeef")

        base_info = self._make_module_info("base", repo_a_path + "/base", "repo_a_dir2")
        fake_registry = {TEST_VERSION: {"base": base_info}}

        writer = self._make_writer()
        writer.driver = driver

        repo_a = self._make_repo_dict(repo_a_id, repo_a_path)

        new_head = "cafebabe"

        with (
            patch(
                "src.indexer.pipeline.build_registry_scan",
                return_value=_scan_for(fake_registry, repo_a_path),
            ),
            patch("src.indexer.pipeline._presence_store", return_value=None),
            patch("src.indexer.pipeline._incremental.get_repo_head", return_value=new_head),
            patch("src.indexer.pipeline._incremental.is_ancestor", return_value=True),
            patch(
                "src.indexer.pipeline._incremental.compute_changed_module_paths",
                return_value={"base"},
            ),
            patch(
                "src.indexer.pipeline._incremental.filter_modules_by_changed",
                return_value={"base": base_info},
            ),
            patch("src.indexer.pipeline.topological_sort", return_value=["base"]),
            patch("src.indexer.pipeline.parser_python.parse_module", return_value=MagicMock(
                module=base_info, models=[],
            )),
            patch("src.indexer.pipeline.parser_xml.parse_module", return_value=MagicMock(views=[])),
            patch("src.indexer.pipeline.parser_qweb.parse_module", return_value=MagicMock(qweb=[])),
            patch("src.indexer.pipeline.parser_js.parse_module_graph", return_value=MagicMock(
                patches=[], components=[],
            )),
        ):
            _index_repo(repo_a, writer, pg_conn=pg_conn, full_reindex=False)

        # Positive control: the changed module really reached the writer, so the
        # propagation assertions below are not vacuous.
        assert writer.write_results.called, "precondition: 'base' must be re-written"

        # repo_c must NOT be reset — it has no dependency on base
        repo_c_sha = repo_store().get_repo_head_sha(repo_c_id)
        assert repo_c_sha == "deadbeef", (
            f"repo_c head_sha should remain 'deadbeef'; got: {repo_c_sha}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([repo_a_id, repo_c_id],))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_dep_propagation_skips_self(self, clean_neo4j, pg_conn, tmp_path):
        """The repo being indexed must NOT reset its own head_sha via propagation.

        Scenario: repo_a has 'base' which self-depends (or another module in
        the same repo depends on it).  The repo we just indexed (repo_a) must
        end up with the new head_sha, NOT NULL.
        """
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store
        from src.indexer.pipeline import _index_repo

        driver = clean_neo4j
        run_migrations(pg_conn)

        # Seed Neo4j: both 'base' and 'sale' in the same repo_a_dir3
        _create_module_with_dep(driver, "base", repo="repo_a_dir3", depends_on=None)
        _create_module_with_dep(driver, "sale", repo="repo_a_dir3", depends_on="base")

        profile_id = repo_store().add_profile("_e2e_self_profile", TEST_VERSION, shared=True)
        repo_a_path = str(tmp_path / "repo_a_dir3")
        (tmp_path / "repo_a_dir3").mkdir()

        repo_a_id = repo_store().add_repo(
            profile_id,
            url="file://a3",
            branch=TEST_VERSION,
            local_path=repo_a_path,
        )
        repo_store().update_repo_head_sha(repo_a_id, "deadbeef")

        base_info = self._make_module_info("base", repo_a_path + "/base", "repo_a_dir3")
        fake_registry = {TEST_VERSION: {"base": base_info}}

        writer = self._make_writer()
        writer.driver = driver

        repo_a = self._make_repo_dict(repo_a_id, repo_a_path)

        new_head = "cafebabe"

        with (
            patch(
                "src.indexer.pipeline.build_registry_scan",
                return_value=_scan_for(fake_registry, repo_a_path),
            ),
            patch("src.indexer.pipeline._presence_store", return_value=None),
            patch("src.indexer.pipeline._incremental.get_repo_head", return_value=new_head),
            patch("src.indexer.pipeline._incremental.is_ancestor", return_value=True),
            patch(
                "src.indexer.pipeline._incremental.compute_changed_module_paths",
                return_value={"base"},
            ),
            patch(
                "src.indexer.pipeline._incremental.filter_modules_by_changed",
                return_value={"base": base_info},
            ),
            patch("src.indexer.pipeline.topological_sort", return_value=["base"]),
            patch("src.indexer.pipeline.parser_python.parse_module", return_value=MagicMock(
                module=base_info, models=[],
            )),
            patch("src.indexer.pipeline.parser_xml.parse_module", return_value=MagicMock(views=[])),
            patch("src.indexer.pipeline.parser_qweb.parse_module", return_value=MagicMock(qweb=[])),
            patch("src.indexer.pipeline.parser_js.parse_module_graph", return_value=MagicMock(
                patches=[], components=[],
            )),
        ):
            _index_repo(repo_a, writer, pg_conn=pg_conn, full_reindex=False)

        # Positive control: the changed module really reached the writer, so the
        # propagation assertions below are not vacuous.
        assert writer.write_results.called, "precondition: 'base' must be re-written"

        # repo_a must NOT be reset — it was the one we just indexed
        repo_a_sha = repo_store().get_repo_head_sha(repo_a_id)
        assert repo_a_sha == new_head, (
            f"repo_a head_sha should be {new_head!r} (not reset); got: {repo_a_sha}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = %s", (repo_a_id,))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_full_reindex_skips_propagation(
        self, clean_neo4j, pg_conn, tmp_path
    ):
        """A full run without a usable baseline and without a ledger does not
        propagate (no head_sha reset): it cannot tell a first index from a
        reset (ADR-0007 W14 note 3). 'deadbeef' is no commit of the checkout,
        and the ledger is stubbed out."""
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store
        from src.indexer.pipeline import _index_repo

        driver = clean_neo4j
        run_migrations(pg_conn)

        _create_module_with_dep(driver, "base", repo="repo_a_dir4", depends_on=None)
        _create_module_with_dep(driver, "mymod", repo="repo_b_dir4", depends_on="base")

        profile_id = repo_store().add_profile("_e2e_full_profile", TEST_VERSION, shared=True)
        repo_a_path = str(tmp_path / "repo_a_dir4")
        repo_b_path = str(tmp_path / "repo_b_dir4")
        (tmp_path / "repo_a_dir4").mkdir()
        (tmp_path / "repo_b_dir4").mkdir()

        repo_a_id = repo_store().add_repo(
            profile_id,
            url="file://a4",
            branch=TEST_VERSION,
            local_path=repo_a_path,
        )
        repo_b_id = repo_store().add_repo(
            profile_id,
            url="file://b4",
            branch=TEST_VERSION,
            local_path=repo_b_path,
        )
        repo_store().update_repo_head_sha(repo_a_id, "deadbeef")
        repo_store().update_repo_head_sha(repo_b_id, "deadbeef")

        base_info = self._make_module_info("base", repo_a_path + "/base", "repo_a_dir4")
        fake_registry = {TEST_VERSION: {"base": base_info}}

        writer = self._make_writer()
        writer.driver = driver

        repo_a = self._make_repo_dict(repo_a_id, repo_a_path)
        new_head = "cafebabe"

        with (
            patch(
                "src.indexer.pipeline.build_registry_scan",
                return_value=_scan_for(fake_registry, repo_a_path),
            ),
            patch("src.indexer.pipeline._presence_store", return_value=None),
            patch("src.indexer.pipeline._incremental.get_repo_head", return_value=new_head),
            patch("src.indexer.pipeline.topological_sort", return_value=["base"]),
            patch("src.indexer.pipeline.parser_python.parse_module", return_value=MagicMock(
                module=base_info, models=[],
            )),
            patch("src.indexer.pipeline.parser_xml.parse_module", return_value=MagicMock(views=[])),
            patch("src.indexer.pipeline.parser_qweb.parse_module", return_value=MagicMock(qweb=[])),
            patch("src.indexer.pipeline.parser_js.parse_module_graph", return_value=MagicMock(
                patches=[], components=[],
            )),
        ):
            _index_repo(repo_a, writer, pg_conn=pg_conn, full_reindex=True)

        # Positive control: the changed module really reached the writer, so the
        # propagation assertions below are not vacuous.
        assert writer.write_results.called, "precondition: 'base' must be re-written"

        # repo_b head_sha must remain unchanged (full reindex skips propagation)
        repo_b_sha = repo_store().get_repo_head_sha(repo_b_id)
        assert repo_b_sha == "deadbeef", (
            f"repo_b head_sha should remain 'deadbeef' after full reindex; got: {repo_b_sha}"
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = ANY(%s)", ([repo_a_id, repo_b_id],))
            cur.execute("DELETE FROM profiles WHERE id = %s", (profile_id,))

    def test_dep_propagation_version_scoped_not_profile_scoped(
        self, clean_neo4j, pg_conn, tmp_path
    ):
        """ADR-0007 W14 fix: propagation is version-scoped, NOT profile-scoped.

        A dependent repo sharing a basename with the changed-version clone is:
          - RESET when it is a DIFFERENT profile but the SAME odoo_version
            (real cross-profile-same-version dependency - must NOT be dropped).
          - NOT reset when it is the same basename at a DIFFERENT odoo_version
            (the cross-version scope leak the fix eliminates).

        Seed Neo4j (all TEST_VERSION): repo_a_dir5 provides 'base';
        'shared_dep_dir' provides 'shared_mod' DEPENDS_ON 'base'.
        Seed PG: repo_a (profile P1, TEST_VERSION); a same-version dependent in
        a DIFFERENT profile P2 with basename 'shared_dep_dir'; a DIFFERENT-version
        clone in profile P3 (98.0) with the SAME basename 'shared_dep_dir'.
        Assert: P2 reset (NULL); P3 unchanged.
        """
        from src.db.migrate import run_migrations
        from src.db.pg import repo_store
        from src.indexer.pipeline import _index_repo

        driver = clean_neo4j
        run_migrations(pg_conn)

        other_version = "98.0"

        # Neo4j (TEST_VERSION only): base in repo_a, shared_mod DEPENDS_ON base.
        _create_module_with_dep(driver, "base", repo="repo_a_dir5", depends_on=None)
        _create_module_with_dep(
            driver, "shared_mod", repo="shared_dep_dir", depends_on="base"
        )

        # PG: three profiles.
        prof_a = repo_store().add_profile("_e2e_vscope_a_profile", TEST_VERSION, shared=True)
        prof_same_ver = repo_store().add_profile(
            "_e2e_vscope_same_profile", TEST_VERSION, shared=True,
        )
        prof_other_ver = repo_store().add_profile(
            "_e2e_vscope_other_profile", other_version, shared=True,
        )

        repo_a_path = str(tmp_path / "repo_a_dir5")
        (tmp_path / "repo_a_dir5").mkdir()
        # Same basename 'shared_dep_dir' under two version-distinct parent dirs.
        same_ver_dep_path = str(tmp_path / "v99" / "shared_dep_dir")
        other_ver_dep_path = str(tmp_path / "v98" / "shared_dep_dir")

        repo_a_id = repo_store().add_repo(
            prof_a, url="file://a5", branch=TEST_VERSION, local_path=repo_a_path
        )
        same_ver_dep_id = repo_store().add_repo(
            prof_same_ver,
            url="file://same-ver-dep",
            branch=TEST_VERSION,
            local_path=same_ver_dep_path,
        )
        other_ver_dep_id = repo_store().add_repo(
            prof_other_ver,
            url="file://other-ver-dep",
            branch=other_version,
            local_path=other_ver_dep_path,
        )
        repo_store().update_repo_head_sha(repo_a_id, "deadbeef")
        repo_store().update_repo_head_sha(same_ver_dep_id, "deadbeef")
        repo_store().update_repo_head_sha(other_ver_dep_id, "deadbeef")

        base_info = self._make_module_info("base", repo_a_path + "/base", "repo_a_dir5")
        fake_registry = {TEST_VERSION: {"base": base_info}}

        writer = self._make_writer()
        writer.driver = driver

        repo_a = self._make_repo_dict(repo_a_id, repo_a_path)
        new_head = "cafebabe"

        with (
            patch(
                "src.indexer.pipeline.build_registry_scan",
                return_value=_scan_for(fake_registry, repo_a_path),
            ),
            patch("src.indexer.pipeline._presence_store", return_value=None),
            patch("src.indexer.pipeline._incremental.get_repo_head", return_value=new_head),
            patch("src.indexer.pipeline._incremental.is_ancestor", return_value=True),
            patch(
                "src.indexer.pipeline._incremental.compute_changed_module_paths",
                return_value={"base"},
            ),
            patch(
                "src.indexer.pipeline._incremental.filter_modules_by_changed",
                return_value={"base": base_info},
            ),
            patch("src.indexer.pipeline.topological_sort", return_value=["base"]),
            patch("src.indexer.pipeline.parser_python.parse_module", return_value=MagicMock(
                module=base_info, models=[],
            )),
            patch("src.indexer.pipeline.parser_xml.parse_module", return_value=MagicMock(views=[])),
            patch("src.indexer.pipeline.parser_qweb.parse_module", return_value=MagicMock(qweb=[])),
            patch("src.indexer.pipeline.parser_js.parse_module_graph", return_value=MagicMock(
                patches=[], components=[],
            )),
        ):
            _index_repo(repo_a, writer, pg_conn=pg_conn, full_reindex=False)

        # Positive control: the changed module really reached the writer, so the
        # propagation assertions below are not vacuous.
        assert writer.write_results.called, "precondition: 'base' must be re-written"

        # Same-version, different-profile dependent MUST be reset (real dependency).
        same_ver_sha = repo_store().get_repo_head_sha(same_ver_dep_id)
        assert same_ver_sha is None, (
            "Same-version cross-profile dependent must be reset (NULL); "
            f"got: {same_ver_sha}. Fix must NOT narrow to profile scope."
        )

        # Different-version same-basename clone MUST NOT be reset (scope leak fixed).
        other_ver_sha = repo_store().get_repo_head_sha(other_ver_dep_id)
        assert other_ver_sha == "deadbeef", (
            "Different-version same-basename clone must NOT be reset; "
            f"got: {other_ver_sha}. Cross-version scope leak."
        )

        # Cleanup
        with pg_conn.cursor() as cur:
            cur.execute(
                "DELETE FROM repos WHERE id = ANY(%s)",
                ([repo_a_id, same_ver_dep_id, other_ver_dep_id],),
            )
            cur.execute(
                "DELETE FROM profiles WHERE id = ANY(%s)",
                ([prof_a, prof_same_ver, prof_other_ver],),
            )
