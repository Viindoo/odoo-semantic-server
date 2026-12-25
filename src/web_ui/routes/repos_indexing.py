# SPDX-License-Identifier: AGPL-3.0-or-later
# src/web_ui/routes/repos_indexing.py
"""Clone + index trigger routes (B3 split from repos.py — pure JSON API).

Mounted by ``repos.py`` under the shared ``/api/repos`` prefix via
``include_router`` — path strings stay byte-identical to the pre-split routes.

``clone_all_pending`` spawns the cloner through
``helpers.subprocess_runner.spawn_cloner`` (shared with ``repos_crud``).
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.requests import Request

from src.db.audit import audit_action
from src.web_ui._json import _json_safe
from src.web_ui.auth import (
    read_access_allowed,
    require_admin,
    require_authenticated,
    resolve_read_scope,
    resolve_tenant_scope_web,
    tenant_write_allowed,
)

_logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/profiles/{profile_id}/clone-all")
@audit_action("profile.clone_all", target_param="profile_id")
async def clone_all_pending(
    profile_id: int, request: Request, _user_id: int = Depends(require_admin)
):
    """Bulk-clone the profile's repos that have no checkout and that OSM may
    clone (``checkout`` = 'missing' in the listing): never one whose directory
    is there, one registered by path, or one being cloned now.

    file:// URLs pointing to existing local directories are short-circuited
    (marked 'cloned' inline without spawning a subprocess). All other repos
    have a ``src.cloner`` subprocess spawned in a background thread, mirroring
    the single-repo clone flow.

    Returns JSON: { ok, profile_id, spawned, short_circuited, total }.
    """
    from pathlib import Path
    from urllib.parse import urlparse

    from src.clone_ops import CHECKOUT_MISSING
    from src.web_ui.helpers.index_runs import checkout_states
    from src.web_ui.helpers.subprocess_runner import spawn_cloner

    # F22: distinguish 404 (profile does not exist) from 200 (profile exists,
    # no repos pending). Check profile existence before listing repos.
    try:
        from src.db.pg import repo_store

        profile = repo_store().get_profile_by_id(profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="Profile not found")

        all_repos = repo_store().get_repos_for_profile_by_id(profile_id)
        states = checkout_states(all_repos)
        repos = [r for r in all_repos if states[r["id"]] == CHECKOUT_MISSING]

        if not repos:
            return JSONResponse(_json_safe({
                "ok": True,
                "profile_id": profile_id,
                "spawned": 0,
                "short_circuited": 0,
                "total": 0,
                "message": "No pending repos to clone.",
            }))

        short_circuited = 0
        spawned = 0

        for r in repos:
            repo_id: int = r["id"]
            url: str = r.get("url", "")

            # Short-circuit file:// URLs with existing local directory
            parsed = urlparse(url)
            if parsed.scheme == "file":
                local_path = (
                    parsed.netloc + parsed.path if parsed.netloc else parsed.path
                )
                if Path(local_path).is_dir():
                    try:
                        repo_store().update_repo_local_path(repo_id, local_path)
                        repo_store().set_clone_status(repo_id, "cloned")
                        short_circuited += 1
                    except Exception as e:
                        _logger.warning(
                            "clone-all: short-circuit failed for repo id=%s: %s",
                            repo_id,
                            e,
                        )
                    continue

            # Spawn the cloner (detached, logged to the repo's clone log)
            try:
                spawn_cloner(repo_id)
                spawned += 1
            except Exception as e:
                _logger.warning(
                    "clone-all: spawn failed for repo id=%s: %s", repo_id, e
                )
    except HTTPException:
        raise
    except Exception as e:
        _logger.warning("clone-all failed for profile %s: %s", profile_id, e)
        return JSONResponse(_json_safe({"error": str(e)}), status_code=500)

    return JSONResponse(_json_safe({
        "ok": True,
        "profile_id": profile_id,
        "spawned": spawned,
        "short_circuited": short_circuited,
        "total": spawned + short_circuited,
    }))


@router.get("/repos/{repo_id}/clone-status")
async def clone_status(request: Request, repo_id: int):
    """Return JSON clone_status for a single repo (used by badge polling).

    Security (IDOR sweep #237):
    - repos.tenant_id scopes visibility; out-of-scope → 404 (no oracle).
    - clone_error_msg redacted for non-admin (may contain filesystem paths / SSH errors).

    Also the repo's module lifecycle view (``head_sha`` vs ``presence_head_sha``,
    ``lifecycle_attention[_at]``, ``lifecycle_counts``); the attention text is
    redacted for non-admin by the shared ``repos._redact_repo_rows``.

    ``log`` (admin only, null for anyone else): the log of the latest clone or
    fetch, whoever made it,
    ``{"path", "tail", "truncated"}`` (``src.job_logs``; ``tail`` null when
    there is no log file). Like ``clone_error_msg`` it carries git/SSH output
    and server paths.
    """
    try:
        from src.db.pg import repo_store

        repo = repo_store().get_repo_by_id(repo_id)
    except Exception as e:
        return JSONResponse(_json_safe({"error": str(e)}), status_code=503)
    if repo is None:
        return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

    # Single resolution: is_admin is derived from the same scope (no double DB read).
    is_admin, scope = resolve_read_scope(request)
    if not read_access_allowed(is_admin, scope, repo.get("tenant_id")):
        return JSONResponse(_json_safe({"error": "not found"}), status_code=404)

    from src.web_ui.routes import repos as repos_module

    lifecycle = repos_module._redact_repo_rows(
        repos_module._attach_lifecycle([dict(repo)]), is_admin=is_admin,
    )[0]
    log = None
    if is_admin:
        from src.job_logs import read_clone_log_tail

        log = read_clone_log_tail(repo["id"])
    return JSONResponse(_json_safe({
        "id": repo["id"],
        "clone_status": repo.get("clone_status", "manual"),
        "error_msg": repo.get("clone_error_msg") if is_admin else None,
        "head_sha": repo.get("head_sha"),
        "presence_head_sha": lifecycle["presence_head_sha"],
        "lifecycle_attention": lifecycle["lifecycle_attention"],
        "lifecycle_attention_at": lifecycle["lifecycle_attention_at"],
        "lifecycle_counts": lifecycle["lifecycle_counts"],
        "log": log,
    }))


class IndexRepoBody(BaseModel):
    no_embed: str = ""
    full: str = ""
    gc: str = ""
    max_workers: str = "1"


def _max_workers_or_refusal(value: str) -> int | JSONResponse:
    """``max_workers`` as an int in [1, 8], or the 422 answer for anything else."""
    try:
        max_workers = int(value)
    except (ValueError, TypeError):
        return JSONResponse(
            _json_safe(
                {
                    "error": f"Invalid max_workers value '{value}': "
                    "must be an integer between 1 and 8."
                }
            ),
            status_code=422,
        )
    if not (1 <= max_workers <= 8):
        return JSONResponse(
            _json_safe(
                {"error": f"max_workers must be between 1 and 8 (got {max_workers})."}
            ),
            status_code=422,
        )
    return max_workers


def _git_operation_refusal(repos: list[dict]) -> JSONResponse | None:
    """409 while a clone or fetch of one of *repos* is running: a run started
    now would skip that repo and still end as done."""
    from src.web_ui.helpers.index_runs import repo_in_git_operation

    repo = repo_in_git_operation(repos)
    if repo is None:
        return None
    return JSONResponse(
        _json_safe({
            "error": (
                f"Repository {repo['url']} (branch {repo['branch']}) is being cloned "
                "or updated. Start indexing when that finishes."
            ),
            "job_id": None,
        }),
        status_code=409,
    )


def _start_profile_index(
    request: Request,
    body: IndexRepoBody,
    *,
    max_workers: int,
    profile_name: str,
    repo_ids: list[int],
    whole_profile: bool,
) -> JSONResponse:
    """Start the ``index-repo --profile`` job of *profile_name*, or answer for
    the run already indexing it. The one path of both index endpoints.

    *repo_ids* are the repositories the request is about: the one clicked, or
    every repository of the profile (*whole_profile*). A run in progress
    answers 200 ``already_running`` when it covers all of them, else 409.
    Without a run, 409 while a git operation holds a repository of the profile.
    """
    from src.db.pg import repo_store
    from src.web_ui.helpers.index_runs import ALL_PROFILES_LABEL, current_profile_runs
    from src.web_ui.helpers.subprocess_runner import spawn_indexer_subcommand

    runs, created, _busy = current_profile_runs(
        [profile_name], repo_ids,
        found=f"when a {'profile' if whole_profile else 'repository'} index was requested",
    )
    run = runs.get(profile_name)
    if run is not None:
        is_admin, _scope = resolve_read_scope(request)
        show_job = is_admin or run.job_label != ALL_PROFILES_LABEL
        what = run.describe(show_job=show_job)
        if all(run.covers(created.get(repo_id)) for repo_id in repo_ids):
            included = (
                "all its repositories are included"
                if whole_profile else "this repository is included"
            )
            return JSONResponse(_json_safe({
                "ok": True,
                "already_running": True,
                "job_id": run.job_id if show_job else None,
                "message": (
                    f"Profile {profile_name} is already being indexed by {what}; "
                    f"{included}."
                ),
            }))
        added = "one of its repositories" if whole_profile else "this repository"
        missed = "all its repositories" if whole_profile else "this repository"
        why = (
            f"which started before {added} was added"
            if run.repos_listed_by is not None
            else f"and its start time cannot be read, so it may not include {missed}"
        )
        return JSONResponse(
            _json_safe({
                "error": (
                    f"Profile {profile_name} is being indexed by {what}, {why}. "
                    "Index again when it finishes."
                ),
                "job_id": run.job_id if show_job else None,
            }),
            status_code=409,
        )

    # Only without a run: a run's own pre-scan fetch holds these locks.
    refusal = _git_operation_refusal(repo_store().get_repos_for_profile(profile_name))
    if refusal is not None:
        return refusal

    argv = ["index-repo", "--profile", profile_name]
    if body.no_embed:
        argv += ["--no-embed"]
    if body.full:
        argv += ["--full"]
    if body.gc:
        # Deprecated no-op (ADR-0056): retirement runs on every index run.
        # The site no longer sends it; accepted for older clients and
        # forwarded so the job log carries the CLI's deprecation line.
        _logger.warning(
            "POST %s: 'gc' is deprecated and has no effect "
            "(ADR-0056: cleanup runs on every index run)", request.url.path,
        )
        argv += ["--gc"]
    if max_workers != 1:
        argv += ["--max-workers", str(max_workers)]

    job_id = spawn_indexer_subcommand(argv, job_label=profile_name)
    return JSONResponse(_json_safe({
        "ok": True,
        "job_id": job_id,
        "message": f"Job #{job_id} started: indexing every repository of profile "
                   f"{profile_name}.",
    }))


@router.post("/repos/{repo_id}/index")
@audit_action("operations.index_repo", target_param="repo_id")
async def index_repo(
    request: Request,
    repo_id: int,
    body: IndexRepoBody,
    _user_id: int = Depends(require_authenticated),
):
    """Index the repo's PROFILE: every repository of it (one ``index-repo
    --profile`` job; the profile is the unit the indexer locks and runs).

    When the profile is already being indexed (its lock is held, or a live job
    of the profile or of ``all`` exists; see ``helpers.index_runs``):

    * the run covers this repo (the repo existed when the run read its
      repository list) -> 200 ``{"ok": true, "already_running": true,
      "job_id": N | null, "message": ...}``, nothing is spawned;
    * it does not (the repo was added after the run started, or the run's
      start cannot be read) -> 409 naming the run: index again when it ends.

    Without a run, 409 while a clone or fetch of a repository of the profile is
    running.

    ``job_id`` is null for a run started outside the Web UI, and for a
    non-admin when the run is an ``all`` job (admin-only).

    W2: open to authenticated non-admin users within their tenant scope.
    Non-admin may only trigger index for repos in their tenant (shared/null is admin-only).
    """
    # Validate max_workers before acquiring a DB connection
    max_workers = _max_workers_or_refusal(body.max_workers)
    if isinstance(max_workers, JSONResponse):
        return max_workers

    try:
        from src.db.pg import repo_store

        repos = repo_store().list_repos()
        repo = next((r for r in repos if r["id"] == repo_id), None)
        if repo is None:
            return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)
        profile_name = repo.get("profile_name")
        if not profile_name:
            return JSONResponse(
                _json_safe({"error": "Repo is not attached to a profile."}),
                status_code=400,
            )

        # W2: write-scope check on repo's tenant_id
        scope = resolve_tenant_scope_web(request)
        if not tenant_write_allowed(scope, repo.get("tenant_id")):
            raise HTTPException(
                status_code=403,
                detail="Write access denied: outside your tenant scope",
            )

        return _start_profile_index(
            request, body, max_workers=max_workers, profile_name=profile_name,
            repo_ids=[repo_id], whole_profile=False,
        )
    except HTTPException:
        raise  # W2: re-raise 403 scope denials before generic catch
    except Exception as e:
        _logger.warning("Index trigger for repo %s failed: %s", repo_id, e)
        return JSONResponse(_json_safe({"ok": False, "error": str(e)}), status_code=500)


@router.post("/profiles/{profile_id}/index")
@audit_action("operations.index_profile", target_param="profile_id")
async def index_profile(
    request: Request,
    profile_id: int,
    body: IndexRepoBody,
    _user_id: int = Depends(require_authenticated),
):
    """Index a profile without naming one of its repositories.

    Body, answers and the already-running rules are those of ``index_repo``;
    here a run in progress must cover every repository of the profile to count
    as ``already_running``, else 409.

    404 unknown profile, 403 outside the write scope (the profile's tenant;
    shared/null is admin-only), 400 a profile with no repositories of its own,
    409 while a clone or fetch of one of them is running.
    """
    max_workers = _max_workers_or_refusal(body.max_workers)
    if isinstance(max_workers, JSONResponse):
        return max_workers

    try:
        from src.db.pg import repo_store

        profile = repo_store().get_profile_by_id(profile_id)
        if profile is None:
            return JSONResponse(_json_safe({"error": "Profile not found."}), status_code=404)

        scope = resolve_tenant_scope_web(request)
        if not tenant_write_allowed(scope, profile.get("tenant_id")):
            raise HTTPException(
                status_code=403,
                detail="Write access denied: outside your tenant scope",
            )

        repos = repo_store().get_repos_for_profile_by_id(profile_id)
        if not repos:
            return JSONResponse(
                _json_safe({
                    "error": f"Profile {profile['name']} has no repositories to index. "
                             "Add a repository first.",
                }),
                status_code=400,
            )

        return _start_profile_index(
            request, body, max_workers=max_workers, profile_name=profile["name"],
            repo_ids=[r["id"] for r in repos], whole_profile=True,
        )
    except HTTPException:
        raise  # re-raise 403 scope denials before generic catch
    except Exception as e:
        _logger.warning("Index trigger for profile %s failed: %s", profile_id, e)
        return JSONResponse(_json_safe({"ok": False, "error": str(e)}), status_code=500)


@router.post("/repos/{repo_id}/reset-embed")
@audit_action("operations.reset_embed", target_param="repo_id")
async def reset_embed(
    request: Request, repo_id: int, _user_id: int = Depends(require_admin)
):
    """Reset head_sha to NULL and spawn index-repo (with embeddings) for the repo's profile.

    The run passes ``--no-embed-reuse``: the button promises to re-embed the
    repo's chunks, which the vector reuse of a full re-index (ADR-0007 W14
    note 3) would otherwise skip for every unchanged chunk text.

    409, head_sha untouched, while the profile is being indexed or a clone or
    fetch of one of its repositories is running."""
    try:
        from src.db.pg import get_pool, repo_store
        from src.indexer.pipeline import indexer_is_running
        from src.web_ui.helpers.subprocess_runner import spawn_indexer_subcommand

        repo = repo_store().get_repo_by_id(repo_id)
        if repo is None:
            return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)

        profile_name = repo["profile_name"]

        with get_pool().checkout() as conn:
            running = indexer_is_running(conn, profile_name)
        if running:
            return JSONResponse(
                _json_safe({
                    "error": (
                        f"Cannot reset embed state: indexer already running for profile "
                        f"{profile_name}. Wait for it to finish."
                    )
                }),
                status_code=409,
            )
        refusal = _git_operation_refusal(repo_store().get_repos_for_profile(profile_name))
        if refusal is not None:
            return refusal

        # Wipe head_sha → forces full re-scan
        repo_store().reset_repo_head_sha(repo_id)

        argv = ["index-repo", "--profile", profile_name, "--no-embed-reuse"]
        job_id = spawn_indexer_subcommand(argv, job_label=profile_name)

        return JSONResponse(_json_safe({
            "ok": True,
            "profile_name": profile_name,
            "job_id": job_id,
        }))

    except Exception as e:
        _logger.warning("Reset embed for repo %s failed: %s", repo_id, e)
        return JSONResponse(
            _json_safe({"ok": False, "error": f"Reset embed failed: {e}"}), status_code=500,
        )


class IndexAllBody(BaseModel):
    no_embed: str = ""
    full: str = ""
    gc: str = ""
    max_workers: str = "1"
    profile_workers: str = "1"


@router.post("/index-all")
@audit_action("operations.index_all")
async def index_all(
    request: Request, body: IndexAllBody, _user_id: int = Depends(require_admin)
):
    """Trigger bulk index-repo --all for every registered profile.

    409 while a profile is being indexed, or a clone or fetch of any repository
    is running.
    """
    # Validate max_workers in [1, 8]
    try:
        max_workers_int = int(body.max_workers)
    except (ValueError, TypeError):
        return JSONResponse(
            _json_safe(
                {
                    "error": f"Invalid max_workers '{body.max_workers}': "
                    "must be an integer between 1 and 8."
                }
            ),
            status_code=422,
        )
    if not (1 <= max_workers_int <= 8):
        return JSONResponse(
            _json_safe(
                {"error": f"max_workers must be between 1 and 8 (got {max_workers_int})."}
            ),
            status_code=422,
        )

    # Validate profile_workers in [1, 4]
    try:
        profile_workers_int = int(body.profile_workers)
    except (ValueError, TypeError):
        return JSONResponse(
            _json_safe(
                {
                    "error": f"Invalid profile_workers '{body.profile_workers}': "
                    "must be an integer between 1 and 4."
                }
            ),
            status_code=422,
        )
    if not (1 <= profile_workers_int <= 4):
        return JSONResponse(
            _json_safe(
                {"error": f"profile_workers must be between 1 and 4 (got {profile_workers_int})."}
            ),
            status_code=422,
        )

    try:
        from src.db.pg import get_pool, repo_store
        from src.indexer.pipeline import indexer_is_running
        from src.web_ui.helpers.subprocess_runner import spawn_indexer_subcommand

        all_profiles = repo_store().list_profiles()
        blocked = []
        with get_pool().checkout() as conn:
            blocked = [p["name"] for p in all_profiles if indexer_is_running(conn, p["name"])]
        if blocked:
            names = ", ".join(blocked)
            return JSONResponse(
                _json_safe(
                    {"error": f"Cannot start index-all: indexer running for: {names}"}
                ),
                status_code=409,
            )
        refusal = _git_operation_refusal(repo_store().list_repos())
        if refusal is not None:
            return refusal

        argv = ["index-repo", "--all"]
        if body.no_embed:
            argv += ["--no-embed"]
        if body.full:
            argv += ["--full"]
        if body.gc:
            # Deprecated no-op (ADR-0056); the site no longer sends it. Accepted
            # for older clients, forwarded for the CLI's deprecation log line.
            _logger.warning(
                "POST /repos/index-all: 'gc' is deprecated and has no effect "
                "(ADR-0056: cleanup runs on every index run)",
            )
            argv += ["--gc"]
        if max_workers_int != 1:
            argv += ["--max-workers", str(max_workers_int)]
        if profile_workers_int != 1:
            argv += ["--profile-workers", str(profile_workers_int)]

        job_id = spawn_indexer_subcommand(argv, job_label="all")
        return JSONResponse(_json_safe({"ok": True, "job_id": job_id}))

    except Exception as e:
        _logger.warning("index-all trigger failed: %s", e)
        return JSONResponse(
            _json_safe({"ok": False, "error": f"index-all failed: {e}"}), status_code=500,
        )
