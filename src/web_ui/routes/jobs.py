# SPDX-License-Identifier: AGPL-3.0-or-later
# src/web_ui/routes/jobs.py
"""Jobs router (M8 — extracted from repos.py per Phase 8 review).

Reason: client polls /api/jobs/{id}/status; original prefix "/api/repos"
caused 404 + stuck job-status banner. Moving to a dedicated router with
prefix="/api/jobs" fixes the URL mismatch without changing client code.
"""
import datetime as _dt
import logging
import re

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from starlette.requests import Request

from src.db.audit import audit_action
from src.db.repo_registry import PROFILE_MISSING
from src.web_ui._json import _json_safe
from src.web_ui.auth import (
    read_access_allowed,
    require_admin,
    resolve_read_scope,
)

_logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/jobs", tags=["jobs"])


# Owner-facing error categories (#237 follow-up). A job owner (tenant) legitimately
# needs to know *why* their own index failed, but the raw error_msg is
# ``str(e)[:1000]`` from the pipeline (or ``str(e)[:500]`` from the cloner) and
# can carry server file paths, repo URLs, or stack traces. Each raw error maps to
# a FIXED, non-internal category string; the raw text is NEVER echoed.
#
# Patterns are whole-token / anchored regexes for the phrases each category is
# meant for, taken from what the producers actually write: git/ssh stderr
# ("fatal: could not read from remote repository", "Permission denied
# (publickey)", "Host key verification failed"), subprocess.CalledProcessError
# ("Command '['git', ...]' returned non-zero exit status 128"),
# subprocess.TimeoutExpired ("... timed out after N seconds"), psycopg2 / neo4j
# driver connection errors, OSError ENOSPC ("No space left on device"), the OOM
# killer (SIGKILL: "exit status -9", "Signals.SIGKILL", "Killed") and parser
# failures (SyntaxError "invalid syntax", manifest files). A bare substring match
# misclassified e.g. "boom" as out-of-memory and "last." as a parse error; an
# unrecognised error falls to the generic default, so the mapping stays
# exhaustive-by-construction and no raw detail can ever reach a non-admin owner.
_JOB_ERROR_CATEGORIES = [
    ((r"\bpermission denied\b", r"\bauthentication failed\b", r"\bauth(entication)? fail",
      r"\bpublickey\b", r"\bdeploy[ _-]key\b", r"\bcould not read from remote repository\b",
      r"\bhost key verification failed\b", r"\bhost key\b", r"\bssh\b"),
     "Repository access failed (authentication / deploy-key). "
     "Verify the repo URL and deploy key."),
    ((r"\[\s*'git'\s*,", r"\bgit (clone|fetch|pull|reset|checkout|rev-parse|ls-files|log)\b",
      r"^fatal:", r"\bfatal: ", r"\bnot a git repository\b", r"\bdubious ownership\b",
      r"\b(clone|fetch) failed\b", r"\bfailed to (clone|fetch)\b", r"\breset --hard\b",
      r"\bremote repository\b", r"\bunknown revision\b", r"\bbad revision\b"),
     "Git operation failed while cloning or updating the repository."),
    ((r"\btimed out\b", r"\btimeout\b", r"\btimeouterror\b", r"\btimeoutexpired\b"),
     "Indexing timed out — try again or narrow the scope."),
    ((r"\bneo4j\b", r"\bbolt://", r"\bpostgres(ql)?\b", r"\bpsycopg2?\b",
      r"\bconnection refused\b", r"\bcould not connect to server\b",
      r"\bcouldn't connect to\b", r"\bconnection pool\b", r"\bpoolerror\b",
      r"\bserviceunavailable\b", r"\bserver closed the connection\b", r"\bdatabase\b"),
     "The indexing backend was temporarily unavailable — please retry shortly."),
    ((r"\bno space left on device\b", r"\bdisk (is )?full\b", r"\bmemoryerror\b",
      r"\bout of memory\b", r"\boom\b", r"\boom-?kill(er|ed)?\b", r"\bsigkill\b",
      r"\bexit status -9\b", r"\bkilled\b"),
     "The server hit a resource limit during indexing. Contact support if it persists."),
    ((r"\bsyntaxerror\b", r"\binvalid syntax\b", r"\bparse ?error\b",
      r"\bfailed to parse\b", r"\bunparseable\b", r"__(manifest|openerp)__\.py\b",
      r"\bmanifest\b", r"\binvalid python\b"),
     "A module failed to parse during indexing."),
]
_JOB_ERROR_PATTERNS = [
    (re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE | re.MULTILINE), summary)
    for patterns, summary in _JOB_ERROR_CATEGORIES
]
_JOB_ERROR_DEFAULT = (
    "Indexing failed due to an internal error. Contact support if it persists."
)


_JOB_ATTENTION_FOR_OWNER = (
    "The index run finished, but it left something an administrator has to look "
    "at. Contact support if it persists."
)


def sanitize_job_error(error_msg):
    """Map a raw indexer error to a fixed owner-facing category (no internal leak).

    Returns ``None`` for an empty error. For a non-empty error, returns the
    fixed category summary of the first category whose whole-token pattern
    matches, NEVER the raw text - so server paths, repo URLs, and stack traces
    in ``error_msg`` cannot leak to a non-admin job owner (#237). Unrecognised
    errors return the generic default.
    """
    if not error_msg:
        return None
    text = str(error_msg)
    for pattern, summary in _JOB_ERROR_PATTERNS:
        if pattern.search(text):
            return summary
    return _JOB_ERROR_DEFAULT


_JOB_LIST_DEFAULT_LIMIT = 50
_JOB_LIST_MAX_LIMIT = 500


@router.get("")
async def list_jobs(
    request: Request, limit: int = _JOB_LIST_DEFAULT_LIMIT,
    _user_id: int = Depends(require_admin),
):
    """Job history for admins: the newest *limit* jobs (1..500, default 50),
    every kind (profile index runs, ``all``, ``core:<version>``, ``patterns``),
    with the raw ``error_msg`` (for ``attention``, a run that finished but
    needs an operator: what needs it). Dead jobs are swept first (same rule as the
    start-up sweep), so a job whose process is gone shows as ``error`` with
    the reason, never as queued or running. Log content is per job, on
    ``GET /api/jobs/{id}/status``."""
    if not 1 <= limit <= _JOB_LIST_MAX_LIMIT:
        return JSONResponse(
            _json_safe({"error": f"limit must be between 1 and {_JOB_LIST_MAX_LIMIT}"}),
            status_code=422,
        )
    try:
        from src.db.pg import job_store

        store = job_store()
        store.mark_dead_jobs(found="when the Web UI listed jobs")
        rows = store.list_all_jobs(limit=limit)
    except Exception as e:
        _logger.warning("Job list failed: %s", e)
        return JSONResponse(_json_safe({"error": str(e)}), status_code=503)
    jobs = [
        {key: row.get(key) for key in (
            "id", "profile_name", "status", "pid", "created_at", "started_at",
            "finished_at", "error_msg",
        )}
        for row in rows
    ]
    return JSONResponse(_json_safe({"jobs": jobs, "limit": limit}))


@router.get("/{job_id}/status")
async def job_status(request: Request, job_id: int):
    """Return JSON status of a single indexer job.

    Security (IDOR fix #237):
    - Resolve job → profile_name → profiles.tenant_id.
    - Apply resolve_tenant_scope_web + is_in_scope: out-of-scope → 404 (no oracle).
    - Jobs with profile_name="all" (bulk admin jobs) or profiles missing from DB
      are admin-only; non-admin always gets 404 for those.
    - Non-admin callers never receive the raw error_msg (it may contain raw
      exceptions, paths, or repos of other tenants): a job owner gets a fixed text.
    - ``log`` (admin only, null for anyone else): ``{"path", "tail",
      "truncated"}`` - the job log's path on the server and its last
      ``JOB_LOG_TAIL_BYTES`` (whole lines; ``tail`` null when there is no log
      file). A log carries what the indexer printed (repository URLs, server
      paths, tracebacks): the same class of detail as the raw ``error_msg``,
      which only admins receive.

    Dead jobs are swept first, so a job whose process is gone is reported as
    ``error`` with the reason.
    """
    try:
        from src.db.pg import job_store, repo_store

        store = job_store()
        try:
            store.mark_dead_jobs(found="when the Web UI read a job status")
        except Exception as e:  # noqa: BLE001 - the status read must not fail on it
            _logger.warning("Job sweep failed: %s", e)
        job = store.get_job(job_id)
    except Exception as e:
        return JSONResponse(_json_safe({"error": str(e)}), status_code=503)

    # Unified 404 for not-found (same code path as out-of-scope — no oracle).
    if job is None:
        return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

    # Single resolution: is_admin is derived from the same scope (no double DB read).
    is_admin, scope = resolve_read_scope(request)
    profile_name = job.get("profile_name") or ""

    # Bulk "all" jobs are admin-only; deny non-admin with 404.
    if not is_admin and profile_name == "all":
        return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

    if not is_admin:
        # Resolve profile → tenant_id; 404 for orphan profiles (no DB row).
        try:
            profile_tenant_id = repo_store().get_profile_tenant_id(profile_name)
        except Exception as e:
            return JSONResponse(_json_safe({"error": str(e)}), status_code=503)

        if profile_tenant_id is PROFILE_MISSING:
            # Profile row doesn't exist — deny with 404 (no existence oracle).
            return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

        # profile_tenant_id is None → shared/global (read_access_allowed → True for all).
        # profile_tenant_id is int → must be in caller's scope.
        if not read_access_allowed(is_admin, scope, profile_tenant_id):
            return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

    pid = job.get("pid")
    is_alive: bool | None = None
    if pid is not None and job.get("status") in ("running", "queued"):
        # Same rule as the start-up sweep and the reset route (#381): a live
        # pid that is not the job's process (reused) is not alive.
        from src.db.job_registry import job_staleness

        is_alive = job_staleness(job) is None

    log = None
    if is_admin:
        from src.job_logs import read_job_log_tail

        log = read_job_log_tail(job["id"])

    if is_admin:
        error_msg = job["error_msg"]
    elif job["status"] == "attention":
        error_msg = _JOB_ATTENTION_FOR_OWNER
    else:
        error_msg = sanitize_job_error(job["error_msg"])

    # Three-way error disclosure (#237 + follow-up):
    #   - admin           → full raw error_msg (operators need the detail)
    #   - non-admin owner → a sanitized category summary (in-scope by the time we
    #     reach here; out-of-scope callers already returned 404 above) so the
    #     owner learns *why* their own index failed without leaking server paths /
    #     repo URLs / stack traces. pid stays admin-only.
    return JSONResponse(_json_safe({
        "id": job["id"],
        "profile_name": job["profile_name"],
        "status": job["status"],
        "pid": job["pid"] if is_admin else None,
        "started_at": job["started_at"],
        "finished_at": job["finished_at"],
        "error_msg": error_msg,
        "created_at": job["created_at"],
        "is_alive": is_alive,
        "log": log,
    }))


@router.post("/{job_id}/reset")
@audit_action("jobs.reset", target_param="job_id")
async def reset_stuck_job(request: Request, job_id: int, _user_id: int = Depends(require_admin)):
    """Force-mark a stuck running or queued job as error when its process is
    gone (:func:`src.db.job_registry.job_staleness`: dead or reused pid, never
    started past the TTL) or it has no pid (#381)."""
    try:
        from src.db.pg import job_store

        job = job_store().get_job(job_id)
        if job is None:
            return JSONResponse(_json_safe({"error": f"Job {job_id} not found."}), status_code=404)
        elif job["status"] not in ("running", "queued"):
            error_msg = (
                f"Job {job_id} is not in 'running' or 'queued' state "
                f"(current: {job['status']})."
            )
            return JSONResponse(
                _json_safe({"error": error_msg}),
                status_code=409,
            )
        else:
            # Same rule as the start-up sweep (job_staleness, #381).
            from src.db.job_registry import job_staleness

            pid = job.get("pid")
            reason = job_staleness(job)
            if reason is None and pid is not None:
                error_msg = f"Job {job_id} process (PID {pid}) is still alive - cannot reset."
                return JSONResponse(
                    _json_safe({"error": error_msg}),
                    status_code=409,
                )
            else:
                job_store().update_job(
                    job_id,
                    status="error",
                    finished_at=_dt.datetime.now(_dt.UTC),
                    error_msg=f"Reset by admin: {reason or 'process not found'}",
                )
                msg = f"Job {job_id} has been reset to error state."
                return JSONResponse(
                    _json_safe({"ok": True, "message": msg})
                )
    except Exception as e:
        _logger.warning("Reset job %d failed: %s", job_id, e)
        return JSONResponse(_json_safe({"error": f"Reset failed: {e}"}), status_code=500)
