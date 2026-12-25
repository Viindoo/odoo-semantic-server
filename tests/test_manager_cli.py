# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integration tests for `python -m src.manager` CLI."""
import os
import subprocess
import sys

import pytest

from src.db.migrate import run_migrations
from tests.conftest import get_test_dsn

pytestmark = pytest.mark.postgres


@pytest.fixture
def migrated_pg(clean_pg):
    run_migrations(clean_pg)
    return clean_pg


def _run(args: list[str], env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "src.manager", *args],
        capture_output=True, text=True, env=env,
    )


def test_add_profile_prints_id(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(
        ["add-profile", "viindoo_17", "--version", "17.0", "--shared"],
        env_extra={"ODOO_SEMANTIC_CONF": str(cfg)},
    )
    assert res.returncode == 0, res.stderr
    assert "viindoo_17" in res.stdout

    import psycopg2
    conn = psycopg2.connect(test_dsn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT name FROM profiles")
        rows = [r[0] for r in cur.fetchall()]
    conn.close()
    assert "viindoo_17" in rows


def test_add_repo_attaches_to_profile(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    env = {"ODOO_SEMANTIC_CONF": str(cfg)}

    repo_dir = tmp_path / "fake_repo"
    repo_dir.mkdir()

    _run(["add-profile", "viindoo_17", "--version", "17.0", "--shared"], env_extra=env)
    res = _run([
        "add-repo", "--profile", "viindoo_17",
        "--url", "github.com/odoo/odoo", "--branch", "17.0",
    ], env_extra=env)
    assert res.returncode == 0, res.stderr

    import psycopg2
    conn = psycopg2.connect(test_dsn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT url FROM repos")
        rows = [r[0] for r in cur.fetchall()]
    conn.close()
    assert "github.com/odoo/odoo" in rows


def test_list_shows_profile_and_repo(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    env = {"ODOO_SEMANTIC_CONF": str(cfg)}
    repo_dir = tmp_path / "y"
    repo_dir.mkdir()

    _run(["add-profile", "viindoo_17", "--version", "17.0", "--shared"], env_extra=env)
    _run([
        "add-repo", "--profile", "viindoo_17",
        "--url", "github.com/x/y", "--branch", "17.0",
    ], env_extra=env)
    res = _run(["list"], env_extra=env)
    assert res.returncode == 0
    assert "viindoo_17" in res.stdout
    assert "github.com/x/y" in res.stdout


def test_unknown_subcommand_exits_nonzero(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(["nope-cmd"], env_extra={"ODOO_SEMANTIC_CONF": str(cfg)})
    assert res.returncode != 0


def test_add_repo_unknown_profile_exits_2(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(
        ["add-repo", "--profile", "does_not_exist",
         "--url", "x", "--branch", "17.0"],
        env_extra={"ODOO_SEMANTIC_CONF": str(cfg)},
    )
    assert res.returncode == 2
    assert "not found" in res.stderr


# --- New validation tests (I1, I2, I3) --------------------------------------

def test_add_profile_rejects_invalid_name(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(
        ["add-profile", "bad name with space!", "--version", "17.0", "--shared"],
        env_extra={"ODOO_SEMANTIC_CONF": str(cfg)},
    )
    assert res.returncode == 1
    assert "invalid" in res.stderr.lower()


def test_add_profile_rejects_invalid_version(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(
        ["add-profile", "viindoo17", "--version", "latest", "--shared"],
        env_extra={"ODOO_SEMANTIC_CONF": str(cfg)},
    )
    assert res.returncode == 1
    assert "version" in res.stderr.lower()


def test_add_profile_without_an_owner_is_refused(migrated_pg, tmp_path):
    """Tenant fail-closed: no --tenant, no --shared, no private --parent -> exit 1,
    nothing written (a forgotten flag never publishes a profile to every key)."""
    from src.db.pg import repo_store

    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    res = _run(["add-profile", "ownerless_17", "--version", "17.0"],
               env_extra={"ODOO_SEMANTIC_CONF": str(cfg)})
    assert res.returncode == 1, res.stderr
    assert "tenant_id is required" in res.stderr
    assert all(p["name"] != "ownerless_17" for p in repo_store().list_profiles())


def test_add_profile_duplicate_friendly_error(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    env = {"ODOO_SEMANTIC_CONF": str(cfg)}
    _run(["add-profile", "dupe17", "--version", "17.0", "--shared"], env_extra=env)
    res = _run(["add-profile", "dupe17", "--version", "17.0", "--shared"], env_extra=env)
    assert res.returncode == 2
    assert "already exists" in res.stderr.lower()


def test_add_repo_url_only_derives_path_and_rejects_local_path(migrated_pg, tmp_path):
    """WI-G/ADR-0034: add-repo takes only a git URL; local_path is server-derived
    and need NOT pre-exist (the clone step creates it). The --local-path flag is
    removed, so passing it is rejected by argparse."""
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    env = {"ODOO_SEMANTIC_CONF": str(cfg)}
    _run(["add-profile", "okprofile17", "--version", "17.0", "--shared"], env_extra=env)
    # URL-only succeeds even though no local dir exists yet (clone creates it).
    res = _run([
        "add-repo", "--profile", "okprofile17",
        "--url", "https://example.com/x", "--branch", "17.0",
    ], env_extra=env)
    assert res.returncode == 0, res.stderr
    # The removed --local-path flag is no longer accepted.
    res2 = _run([
        "add-repo", "--profile", "okprofile17",
        "--url", "https://example.com/y", "--branch", "17.0",
        "--local-path", str(tmp_path / "no_such_dir"),
    ], env_extra=env)
    assert res2.returncode != 0


# ---------------------------------------------------------------------------
# clone-profile unit tests (no Docker — mocked repo_store + subprocess)
# ---------------------------------------------------------------------------

def _make_args(**kwargs):
    """Build a minimal argparse-like Namespace for _cmd_clone_profile."""
    import argparse
    defaults = {
        "profile_name": "myprofile",
        "include_ancestors": False,
        "ssh_key_id": None,
        "max_parallel": 4,
    }
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _make_repo(repo_id: int, url: str, clone_status: str = "manual"):
    return {
        "id": repo_id,
        "url": url,
        "branch": "17.0",
        "clone_status": clone_status,
        "ssh_key_id": None,
        "profile_id": 1,
    }


def test_clone_profile_short_circuits_existing_file_paths(tmp_path):
    """file:// URL pointing to an existing directory → clone_status='cloned', no subprocess."""
    from unittest.mock import MagicMock, patch

    from src.manager.__main__ import _cmd_clone_profile

    repo = _make_repo(1, f"file://{tmp_path}")
    store = MagicMock()
    store.get_repos_for_profile.return_value = [repo]

    with (
        patch("src.db.pg.repo_store", return_value=store),
        patch("src.manager.__main__.repo_store", return_value=store),
        patch("subprocess.run") as mock_subproc,
    ):
        rc = _cmd_clone_profile(_make_args(), conn=None)

    assert rc == 0
    store.update_repo_local_path.assert_called_once_with(1, str(tmp_path))
    store.set_clone_status.assert_called_once_with(1, "cloned")
    mock_subproc.assert_not_called()


def test_clone_profile_skips_already_cloned(tmp_path):
    """Repos with clone_status='cloned' are filtered out before processing."""
    from unittest.mock import MagicMock, patch

    from src.manager.__main__ import _cmd_clone_profile

    repo = _make_repo(2, f"file://{tmp_path}", clone_status="cloned")
    store = MagicMock()
    store.get_repos_for_profile.return_value = [repo]

    with (
        patch("src.db.pg.repo_store", return_value=store),
        patch("src.manager.__main__.repo_store", return_value=store),
        patch("subprocess.run") as mock_subproc,
    ):
        rc = _cmd_clone_profile(_make_args(), conn=None)

    assert rc == 0
    store.update_repo_local_path.assert_not_called()
    store.set_clone_status.assert_not_called()
    mock_subproc.assert_not_called()


def test_clone_profile_max_parallel_caps_workers(tmp_path):
    """--max-parallel 2 must not exceed 2 concurrent subprocesses for 8 repos."""
    import threading
    from unittest.mock import MagicMock, patch

    from src.manager.__main__ import _cmd_clone_profile

    # Use a nonexistent file:// path so they go through subprocess path
    repos = [_make_repo(i, f"https://github.com/org/repo{i}.git") for i in range(1, 9)]
    store = MagicMock()
    store.get_repos_for_profile.return_value = repos

    lock = threading.Lock()
    counter = {"current": 0, "peak": 0}

    def fake_run(*args, **kwargs):
        with lock:
            counter["current"] += 1
            counter["peak"] = max(counter["peak"], counter["current"])
        import time
        time.sleep(0.02)  # small sleep to allow concurrency to show
        with lock:
            counter["current"] -= 1
        result = MagicMock()
        result.returncode = 0
        return result

    with (
        patch("src.db.pg.repo_store", return_value=store),
        patch("src.manager.__main__.repo_store", return_value=store),
        patch("subprocess.run", side_effect=fake_run),
    ):
        rc = _cmd_clone_profile(_make_args(max_parallel=2), conn=None)

    assert rc == 0
    assert counter["peak"] <= 2, f"peak concurrency was {counter['peak']}, expected ≤ 2"


def test_add_repo_on_a_used_clone_directory_exits_2_with_one_line(migrated_pg, tmp_path):
    test_dsn = get_test_dsn()
    if test_dsn is None:
        pytest.skip("PostgreSQL not available (PG_ADMIN_DSN not set)")
    cfg = tmp_path / "odoo-semantic.conf"
    cfg.write_text(f"[database]\npg_dsn = {test_dsn}\n")
    env = {"ODOO_SEMANTIC_CONF": str(cfg)}
    _run(["add-profile", "viindoo_17", "--version", "17.0", "--shared"], env_extra=env)
    add = ["add-repo", "--profile", "viindoo_17", "--branch", "17.0", "--url"]
    first = _run([*add, "https://example.invalid/a/addons"], env_extra=env)

    second = _run([*add, "https://example.invalid/b/addons"], env_extra=env)
    nameless = _run([*add, "https://example.invalid/b/.."], env_extra=env)

    assert first.returncode == 0, first.stderr
    for res, cause in ((second, "example.invalid/a/addons"), (nameless, "clone directory")):
        assert res.returncode == 2, res.stderr
        assert cause in res.stderr and "Traceback" not in res.stderr


def test_clone_profile_clones_the_missing_checkouts_only(tmp_path, monkeypatch):
    """Never a checkout that is there (an operator's, registered by path) and
    never one OSM does not make."""
    from unittest.mock import MagicMock, patch

    from src.git_utils import default_clone_dir
    from src.manager.__main__ import _cmd_clone_profile

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    there = tmp_path / "operator"
    there.mkdir()
    rows = [
        (1, there, "manual"),                                       # present
        (2, tmp_path / "unmounted", "manual"),                      # by path, gone
        (3, default_clone_dir("myprofile", "x/vanished"), "cloned"),
        (4, default_clone_dir("myprofile", "x/never"), "manual"),   # missing
    ]
    store = MagicMock()
    store.get_repos_for_profile.return_value = [
        {**_make_repo(i, f"https://example.invalid/o/r{i}.git", status),
         "local_path": str(path)}
        for i, path, status in rows
    ]

    with (
        patch("src.db.pg.repo_store", return_value=store),
        patch("src.manager.__main__.repo_store", return_value=store),
        patch("subprocess.run") as run,
    ):
        run.return_value.returncode = 0
        rc = _cmd_clone_profile(_make_args(), conn=None)

    assert rc == 0
    assert [call.args[0][-1] for call in run.call_args_list] == ["4"]
