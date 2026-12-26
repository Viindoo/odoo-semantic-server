# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Systemd service file guard — unit tests (no Docker needed).

Asserts that every EnvironmentFile directive in systemd service files uses
the optional-file syntax (``EnvironmentFile=-/path``) so that a missing .env
file does not cause systemd to fail the unit with ``Result: resources`` and
trigger an infinite restart loop.

Background: the Web UI Python code gracefully warns when FERNET_KEY is absent
and continues running.  Requiring the .env file at the systemd level defeats
that graceful handling — 1146 restart loops were observed in production when
the file was absent on a fresh deployment.

Note: the ``systemd/`` directory with ``%i``/``%h`` instance-unit templates was
removed.  Those specifiers are only valid for *instance* units
(``foo@bar.service``), but ``install.sh --systemd`` deploys them as *regular*
units, causing ``systemd-analyze verify`` to report
``Invalid user/group name or numeric ID``.  All unit files are now under
``docs/deploy/`` (Variant A — production canonical).

Reference: systemd.exec(5) — prefix ``-`` means "ignore if file missing".
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent

# Only docs/deploy/ is canonical now; systemd/ (Variant B) has been removed.
SERVICE_FILE_PATTERNS = [
    "docs/deploy/*.service",
]


def _collect_service_files():
    """Return all .service files tracked in the repo."""
    found = []
    for pattern in SERVICE_FILE_PATTERNS:
        found.extend(sorted(REPO_ROOT.glob(pattern)))
    return found


def test_environment_file_is_optional_in_all_templates():
    """Every EnvironmentFile= line must use the optional-file prefix ``-``.

    Systemd silently skips the file when the path is prefixed with ``-``.
    Without the prefix, a missing file causes the unit to enter failed state
    and restart in a tight loop.
    """
    service_files = _collect_service_files()
    assert service_files, (
        "No .service files found under docs/deploy/."
        " Check SERVICE_FILE_PATTERNS in this test if the directory layout changed."
    )

    violations = []
    for service_file in service_files:
        content = service_file.read_text()
        for lineno, line in enumerate(content.splitlines(), start=1):
            stripped = line.strip()
            # Must be an EnvironmentFile directive that is NOT already optional
            if stripped.startswith("EnvironmentFile=") and not stripped.startswith(
                "EnvironmentFile=-"
            ):
                violations.append(
                    f"  {service_file.relative_to(REPO_ROOT)}:{lineno}: {stripped}"
                )

    assert not violations, (
        "EnvironmentFile directives without the optional-file prefix '-' found:\n"
        + "\n".join(violations)
        + "\n\n"
        "Fix: change 'EnvironmentFile=/path' to 'EnvironmentFile=-/path'.\n"
        "Without the '-', systemd fails the unit when the file is absent,\n"
        "causing an infinite restart loop (Result: resources)."
    )


def test_service_files_are_present():
    """Sanity check: the expected canonical service files exist and are non-empty."""
    expected = [
        REPO_ROOT / "docs" / "deploy" / "odoo-semantic-mcp.service",
        REPO_ROOT / "docs" / "deploy" / "odoo-semantic-webui.service",
    ]
    for path in expected:
        assert path.exists(), f"Expected service file not found: {path}"
        assert path.stat().st_size > 0, f"Service file is empty: {path}"


# ---------------------------------------------------------------------------
# FERNET_KEY LoadCredential guard (issue #355 fetch-gap fix)
# ---------------------------------------------------------------------------

# Every unit whose ExecStart transitively runs `index-repo` (which calls
# `refresh_before_scan` -> `git fetch` on every configured repo, all SSH in
# prod) or otherwise needs to decrypt a stored SSH key / FERNET-encrypted
# blob at runtime MUST provision FERNET_KEY via the systemd credential store
# (ADR-0020). A missing LoadCredential= here means the unit's git fetch step
# silently falls back to indexing on-disk state only (see #355).
_FERNET_LOADCREDENTIAL_UNITS = (
    "odoo-semantic-reindex.service",
    "odoo-semantic-webui.service",
    "odoo-semantic-backup.service",
)


def test_fernet_consumer_units_load_fernet_credential():
    """Units that need FERNET_KEY at runtime must ship an active LoadCredential=.

    Covers the reindex unit specifically because its `index-repo --all` run
    fetches every configured repo (all SSH in production) before scanning -
    without FERNET_KEY that fetch cannot decrypt the stored SSH key and the
    nightly job silently degrades to on-disk-only indexing (issue #355).
    """
    missing = []
    for unit_name in _FERNET_LOADCREDENTIAL_UNITS:
        unit_path = REPO_ROOT / "docs" / "deploy" / unit_name
        assert unit_path.exists(), f"Expected service file not found: {unit_path}"
        content = unit_path.read_text()
        has_active_directive = any(
            line.strip() == "LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY"
            for line in content.splitlines()
        )
        if not has_active_directive:
            missing.append(unit_name)

    assert not missing, (
        "Expected an active 'LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY' "
        "line in each of these unit files, found none in:\n"
        + "\n".join(f"  docs/deploy/{name}" for name in missing)
        + "\n\nSee ADR-0020 + issue #355: any unit whose ExecStart reaches "
        "src.indexer.pipeline_repo.refresh_before_scan (git fetch on SSH repos) "
        "needs FERNET_KEY to decrypt stored SSH keys, or the fetch silently "
        "no-ops and the job indexes stale on-disk state only."
    )


# ---------------------------------------------------------------------------
# systemd-analyze verify regression test
# ---------------------------------------------------------------------------

# Fatal markers emitted by systemd-analyze when a unit has syntax or specifier
# errors (e.g. %i/%h in a regular unit).  These strings appear on stderr and
# indicate the unit *will not start* — they are distinct from non-fatal
# warnings about missing binaries or users which are expected on CI runners.
_FATAL_MARKERS = (
    "Unit configuration has fatal error",
    "has a bad unit file setting",
    "Invalid user/group name or numeric ID",
)


def test_service_files_pass_systemd_analyze_verify():
    """Service files in docs/deploy/ must have no fatal systemd syntax errors.

    Uses ``systemd-analyze verify`` to catch specifier bugs (e.g. ``%i``/``%h``
    in a regular unit) and other fatal configuration mistakes.  The test is
    skipped automatically when ``systemd-analyze`` is not available (e.g. macOS
    or minimal CI containers).

    Exit-code semantics: ``systemd-analyze verify`` exits non-zero when the
    target binary is missing or the user does not exist on the runner — those
    are expected on CI and are *not* treated as failures here.  Only the fatal
    marker strings in stderr indicate a real unit-file bug.
    """
    if not shutil.which("systemd-analyze"):
        import pytest

        pytest.skip("systemd-analyze not available on this runner")

    service_files = _collect_service_files()
    assert service_files, "No .service files found under docs/deploy/."

    fatal_findings = []
    for service_file in service_files:
        # Copy to an isolated temp dir so systemd-analyze does not pick up
        # stale files from /tmp/ or other locations via transitive dependency
        # resolution (it scans the directory of the verified file for peers).
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_copy = Path(tmpdir) / service_file.name
            tmp_copy.write_text(service_file.read_text())

            result = subprocess.run(
                ["systemd-analyze", "verify", str(tmp_copy)],
                capture_output=True,
                text=True,
            )
            combined = result.stdout + result.stderr
            for marker in _FATAL_MARKERS:
                if marker in combined:
                    fatal_findings.append(
                        f"  {service_file.relative_to(REPO_ROOT)}: "
                        f"systemd-analyze reports fatal error — {marker!r}\n"
                        f"  Full output:\n"
                        + "\n".join(f"    {ln}" for ln in combined.splitlines())
                    )
                    break  # one report per file is enough

    assert not fatal_findings, (
        "systemd-analyze verify found fatal errors in service files:\n\n"
        + "\n\n".join(fatal_findings)
        + "\n\n"
        "Common causes: %i/%h specifiers in a regular (non-instance) unit, "
        "malformed section headers, or unknown directives."
    )


# ---------------------------------------------------------------------------
# MCP entrypoint + Documentation URL guard (#381 systemd drift)
# ---------------------------------------------------------------------------

def _directive(path: Path, key: str) -> list[str]:
    """The values of *key*, as systemd reads them: a line ending in a
    backslash is joined with the next one (the backslash becomes a space)."""
    import re

    text = re.sub(r"\\\n", " ", path.read_text(encoding="utf-8"))
    return [
        line.split("=", 1)[1].strip()
        for line in text.splitlines()
        if line.strip().startswith(f"{key}=") and line.split("=", 1)[1].strip()
    ]


def test_mcp_units_start_the_single_instance_entrypoint():
    """GUARD: the MCP unit (and its override example) runs ``python -m src.mcp``.

    ``-m src.mcp.server`` runs server.py as ``__main__``: the tool modules then
    re-import it under its real name and the process holds two FastMCP
    instances (issue behind src/mcp/__main__.py). Production's installed unit
    still carried that legacy form (#381); the template is the target it
    converges to, so it must never drift back.
    """
    import importlib.util

    units = [
        REPO_ROOT / "docs" / "deploy" / "odoo-semantic-mcp.service",
        REPO_ROOT / "docs" / "deploy" / "overrides" / "odoo-semantic-mcp.service.d"
        / "local-paths.conf.example",
    ]
    for unit in units:
        (exec_start,) = _directive(unit, "ExecStart")
        argv = exec_start.split()
        module = argv[argv.index("-m") + 1]
        assert module == "src.mcp", f"{unit.name}: ExecStart runs -m {module}"
        assert importlib.util.find_spec(f"{module}.__main__") is not None


# ---------------------------------------------------------------------------
# osm-alert@.service actually notifies (#383 item 1)
# ---------------------------------------------------------------------------

_ALERT_UNIT = REPO_ROOT / "docs" / "deploy" / "osm-alert@.service"


def test_alert_hook_runs_the_notifier_as_the_service_user():
    """The shipped hook mails the admins; the printf-only body that let 32
    failed nightly runs go unseen (2026-08-25..09-25) must not come back."""
    import importlib.util

    (exec_start,) = _directive(_ALERT_UNIT, "ExecStart")
    argv = exec_start.split()
    assert argv[argv.index("-m") + 1] == "src.ops.alert_notify"
    assert argv[-2:] == ["--unit", "%i"]
    assert importlib.util.find_spec("src.ops.alert_notify") is not None
    assert "printf" not in exec_start
    assert _directive(_ALERT_UNIT, "User") == ["odoo-semantic"]
    assert _directive(_ALERT_UNIT, "StateDirectory") == ["osm-alert"]
    # The SMTP_* and PG_DSN come from the files the Web UI already reads.
    env_files = _directive(_ALERT_UNIT, "EnvironmentFile")
    assert "-/home/odoo-semantic/odoo-semantic-mcp/.env" in env_files
    assert "-/home/odoo-semantic/etc/webui.env" in env_files
    # An alert must never fan out into more alerts.
    assert _directive(_ALERT_UNIT, "OnFailure") == []


def test_every_on_failure_hook_is_spelled_osm_alert_at_n():
    """One spelling, so the dedupe key never splits between `x` and `x.service`."""
    units = [
        *_collect_service_files(),
        *sorted((REPO_ROOT / "ops").rglob("*.service.template")),
    ]
    seen = 0
    for unit in units:
        for value in _directive(unit, "OnFailure"):
            seen += 1
            assert value == "osm-alert@%n", f"{unit.relative_to(REPO_ROOT)}: {value}"
    assert seen >= 7


def test_file_logged_units_write_the_run_start_marker_first():
    """The notifier reads only this run's lines after `osm-run-start ...
    invocation=<id>`; a file-logged unit without it would mail an older run's
    lifecycle block as if it were this run's."""
    for unit in _collect_service_files():
        if not any(v.startswith(("append:", "file:")) for v in _directive(unit, "StandardOutput")):
            continue
        pre = _directive(unit, "ExecStartPre")
        assert pre, f"{unit.name}: no ExecStartPre"
        assert "osm-run-start" in pre[0] and "invocation=$$INVOCATION_ID" in pre[0], (
            f"{unit.name}: first ExecStartPre must write the run-start marker"
        )


def test_the_nightly_reindex_keeps_the_alert_admin_cache_fresh():
    """The cached admin list (used when the DB is down) expires after
    OSM_ALERT_ADMIN_CACHE_MAX_DAYS; the nightly run refreshes it into the
    alert hook's own StateDirectory, and can never fail or hold the run."""
    reindex = REPO_ROOT / "docs" / "deploy" / "odoo-semantic-reindex.service"
    (state_dir,) = _directive(_ALERT_UNIT, "StateDirectory")
    refresh = [v for v in _directive(reindex, "ExecStartPre") if "--refresh-admins" in v]
    assert len(refresh) == 1
    (cmd,) = refresh
    assert cmd.startswith("-"), "a failed refresh must not fail the nightly run"
    assert f"OSM_ALERT_STATE_DIR=/var/lib/{state_dir}" in cmd
    assert "-m src.ops.alert_notify --refresh-admins" in cmd


def test_the_nightly_reindex_waits_for_a_running_backup():
    """A backup still running at 00:00 (slow night, or a retry) must finish before
    the reindex writes: Neo4j is exported online, so a run during the export
    leaves a bundle whose graph and PostgreSQL disagree. The wait is bounded by
    a finite backup start timeout (a oneshot's default is infinite)."""
    deploy = REPO_ROOT / "docs" / "deploy"
    reindex = deploy / "odoo-semantic-reindex.service"
    backup = deploy / "odoo-semantic-backup.service"
    after = " ".join(_directive(reindex, "After")).split()
    assert "odoo-semantic-backup.service" in after
    # Ordering only: a failed backup must not stop the nightly run.
    for key in ("Requires", "Requisite", "BindsTo"):
        assert not any("odoo-semantic-backup" in v for v in _directive(reindex, key))
    (timeout,) = _directive(backup, "TimeoutStartSec")
    assert timeout not in ("0", "infinity")


def _backup_condition_argv() -> list[str]:
    """The backup unit's ExecCondition= as the argv systemd runs (``$$`` is a
    literal ``$``; systemd splits the line with shell-like quoting)."""
    import shlex

    backup = REPO_ROOT / "docs" / "deploy" / "odoo-semantic-backup.service"
    (condition,) = _directive(backup, "ExecCondition")
    return [part.replace("$$", "$") for part in shlex.split(condition)]


def _run_backup_condition(
    tmp_path: Path, reindex_state: str | None, *, pgrep: tuple[int, str] = (1, ""),
) -> subprocess.CompletedProcess:
    """Run the condition with stubs: ``systemctl`` reports *reindex_state* for
    odoo-semantic-reindex.service (None: systemctl fails), ``pgrep`` exits
    ``pgrep[0]`` printing ``pgrep[1]`` and records its arguments."""
    import os

    stub = tmp_path / "systemctl"
    answer = "exit 1" if reindex_state is None else f"echo {reindex_state}"
    stub.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *"--property=ActiveState --value odoo-semantic-reindex.service"*)'
        f" {answer};;\n"
        '  *) echo "unexpected systemctl $*" >&2; exit 99;;\n'
        "esac\n"
    )
    stub.chmod(0o755)
    code, out = pgrep
    pgrep_stub = tmp_path / "pgrep"
    pgrep_stub.write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do printf "%s\\n" "$a"; done > "{tmp_path}/pgrep.args"\n'
        + (f"echo {out}\n" if out else "")
        + f"exit {code}\n"
    )
    pgrep_stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    return subprocess.run(
        _backup_condition_argv(), capture_output=True, text=True, env=env, timeout=10,
    )


@pytest.mark.parametrize(
    "state", ["activating", "active", "reloading", "deactivating"],
)
def test_a_backup_never_starts_while_the_reindex_runs(tmp_path, state):
    """After a failed backup attempt the reindex is not held back (no backup job
    exists during RestartSec), so the restarted backup must refuse to run beside
    it. The refusal is a FAILURE (ExecCondition exit 255), never a silent skip
    (1-254): a night without a backup must reach the admins through OnFailure=,
    and the journal line says why. A running oneshot is ``activating``, which
    ``systemctl is-active`` does not count."""
    result = _run_backup_condition(tmp_path, state)

    assert result.returncode == 255, (result.returncode, result.stderr)
    assert "odoo-semantic-reindex.service is " + state in result.stderr


@pytest.mark.parametrize("state", ["inactive", "failed"])
def test_a_backup_runs_when_no_index_run_is_running(tmp_path, state):
    result = _run_backup_condition(tmp_path, state, pgrep=(1, ""))

    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stderr == ""


def test_a_backup_never_starts_while_a_web_ui_index_run_runs(tmp_path):
    """A Web UI index job is a plain process (``python -m src.indexer
    index-repo ... --job-id N``), invisible to the unit state check."""
    result = _run_backup_condition(tmp_path, "inactive", pgrep=(0, "4242"))

    assert result.returncode == 255, (result.returncode, result.stderr)
    assert "an index run is running (pid 4242" in result.stderr
    args = (tmp_path / "pgrep.args").read_text().splitlines()
    assert args[:1] == ["-u"] and "-f" in args
    pattern = args[-1]
    import re
    assert re.search(pattern, "/home/odoo-semantic/.venv/odoo-semantic-mcp/bin/python -m "
                     "src.indexer index-repo --profile p --job-id 7")
    assert re.search(pattern, "/usr/bin/python3.12 -m src.indexer reembed-stubs --profile p")
    assert not re.search(pattern, "/usr/bin/python3 -m src.indexer lifecycle-audit --all")
    # The guard's own shell command line holds the pattern text: never itself.
    assert not re.search(pattern, " ".join(_backup_condition_argv()))


@pytest.mark.parametrize(
    ("state", "pgrep", "says"),
    [(None, (1, ""), "systemctl could not read"), ("inactive", (2, ""), "pgrep failed")],
    ids=["systemctl-fails", "pgrep-fails"],
)
def test_the_guard_fails_closed_when_it_cannot_tell(tmp_path, state, pgrep, says):
    """A guard that cannot tell refuses the backup: a missed backup is mailed,
    an inconsistent bundle is silent."""
    result = _run_backup_condition(tmp_path, state, pgrep=pgrep)

    assert result.returncode == 255, (result.returncode, result.stderr)
    assert says in result.stderr


def test_the_guard_sees_a_real_index_process_and_not_itself(tmp_path):
    """Real pgrep, real regex: a process whose command line is a Web UI index
    job is refused; with none running the guard (whose own command line holds
    the pattern) lets the backup run.

    Repeatable on a box where the same user runs an indexer: ``pgrep`` is
    wrapped to the real binary restricted to this test's children
    (``-P <pytest pid>``), so only the fake job and the guard's own shell can
    match; the fake job also carries a unique marker."""
    import os
    import uuid

    real_pgrep = shutil.which("pgrep")
    if not real_pgrep:
        pytest.skip("pgrep not available")
    stub = tmp_path / "systemctl"
    stub.write_text("#!/bin/sh\necho inactive\n")
    stub.chmod(0o755)
    wrapper = tmp_path / "pgrep"
    wrapper.write_text(f'#!/bin/sh\nexec {real_pgrep} -P {os.getpid()} "$@"\n')
    wrapper.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    clean = subprocess.run(
        _backup_condition_argv(), capture_output=True, text=True, env=env, timeout=10,
    )
    marker = f"osm-guard-test-{uuid.uuid4().hex}"
    fake = subprocess.Popen([
        "bash", "-c",
        f'exec -a "{tmp_path}/bin/python -m src.indexer index-repo --profile {marker} '
        '--job-id 9" sleep 30',
    ])
    try:
        import time
        deadline = time.monotonic() + 5
        while marker not in Path(f"/proc/{fake.pid}/cmdline").read_bytes().decode(
            errors="replace",
        ):
            assert time.monotonic() < deadline, "the fake index job never started"
            time.sleep(0.05)
        busy = subprocess.run(
            _backup_condition_argv(), capture_output=True, text=True, env=env, timeout=10,
        )
    finally:
        fake.kill()
        fake.wait()

    assert clean.returncode == 0, clean.stderr
    assert busy.returncode == 255, busy.stderr
    assert f"pid {fake.pid}" in busy.stderr


def test_the_backup_refusal_is_reported_not_skipped():
    """The refusal reaches the admins: the unit has OnFailure= and the
    condition is not ``-``-prefixed (a ``-`` would turn 255 into a pass)."""
    backup = REPO_ROOT / "docs" / "deploy" / "odoo-semantic-backup.service"
    (condition,) = _directive(backup, "ExecCondition")
    assert not condition.startswith(("-", "+", "!", ":", "@")), condition
    assert _directive(backup, "OnFailure") == ["osm-alert@%n"]
    assert _backup_condition_argv()[:2] == ["/bin/sh", "-c"]


def test_the_reindex_log_rotates_without_moving_the_open_file():
    """The reindex unit opens its log once (StandardOutput=append:) and runs at
    00:00, inside logrotate's daily window. A rename-and-compress rotation left
    the run writing to a deleted file (2026-10-25: every line after 00:37 lost)
    and osm-alert@ reading an empty log, so the stanza that covers that path
    must copy and truncate in place."""
    import fnmatch

    reindex = REPO_ROOT / "docs" / "deploy" / "odoo-semantic-reindex.service"
    (target,) = {v.split(":", 1)[1] for v in _directive(reindex, "StandardOutput")
                 if v.startswith("append:")}
    text = (REPO_ROOT / "docs" / "deploy" / "logrotate.d" / "odoo-semantic").read_text(
        encoding="utf-8")
    stanzas = re.findall(r"^([^#\n{]+)\{([^}]*)\}", text, flags=re.M)
    covering = [body for head, body in stanzas
                if any(fnmatch.fnmatch(target, pat) for pat in head.split())]
    assert len(covering) == 1, covering
    directives = {line.split()[0] for line in covering[0].splitlines() if line.strip()}
    assert "copytruncate" in directives
    assert "create" not in directives


def test_the_operations_page_and_docs_name_where_each_unit_logs():
    """An operator sent to the journal for a unit that logs to a file finds
    nothing there: for every unit, the runbooks read the journal only when the
    unit writes to it, and the Operations page and deploy guide name the
    reindex unit's own log file."""
    logs = {}
    for unit in _collect_service_files():
        (out,) = _directive(unit, "StandardOutput")
        logs[unit.stem] = out.split(":", 1)[1] if out.startswith(("append:", "file:")) else out
    reindex_log = logs["odoo-semantic-reindex"]
    assert reindex_log.startswith("/var/log/"), "positive control: a file-logged unit"

    docs = REPO_ROOT / "docs"
    wrong = []
    for path in docs.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for unit in re.findall(r"journalctl[^\n`]*? -u '?([a-z@-]+)", text):
            if logs.get(unit, "journal") != "journal":
                wrong.append(f"{path.relative_to(REPO_ROOT)}: journalctl -u {unit}")
    assert not wrong, wrong

    page = (REPO_ROOT / "site/src/pages/admin/operations.astro").read_text(encoding="utf-8")
    guide = (docs / "deploy.md").read_text(encoding="utf-8")
    for name, text in (("operations.astro", page), ("deploy.md", guide)):
        named = set(re.findall(r"/var/log/[\w./-]*odoo-semantic-reindex\.log", text))
        assert named == {reindex_log}, f"{name}: {named}"
    assert "system journal" not in page


def test_drift_audit_covers_the_alert_hook():
    script = (REPO_ROOT / "scripts" / "check-systemd-overrides.sh").read_text()
    assert '"osm-alert@.service"' in script


def test_documentation_urls_name_the_server_repo():
    """GUARD: every template's Documentation= points at this repo
    (Viindoo/odoo-semantic-server), not the pre-rename odoo-semantic-mcp."""
    for unit in _collect_service_files():
        for url in _directive(unit, "Documentation"):
            if "github.com/Viindoo/" in url:
                assert url.startswith("https://github.com/Viindoo/odoo-semantic-server"), (
                    f"{unit.name}: {url}"
                )
