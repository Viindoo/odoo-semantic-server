# SPDX-License-Identifier: AGPL-3.0-or-later
# src/web_ui/routes/repos_crud.py
"""Repo CRUD + SSH key listing + core-symbol-counts routes (B3 split from repos.py).

Mounted by ``repos.py`` under the shared ``/api/repos`` prefix via
``include_router`` — path strings stay byte-identical to the pre-split routes.

``add_repo`` (one repository) and ``add_repos`` (up to ``_MAX_BATCH_REPOS`` on
one profile) register each repository through ``_register_repo``, so both
apply the same rules: ``git_utils.repo_url_problem`` for the URL (also applied
by ``update_repo``) and one repository per clone directory in a profile
(``RepoStore.add_repo`` / ``update_repo``). Only ``add_repo`` starts a clone;
the repositories of ``add_repos`` are cloned by the next index run.

``add_repo``'s SSH-clone spawn goes through
``helpers.subprocess_runner.spawn_cloner``; the test patch surface
``src.web_ui.routes.repos.subprocess.Popen`` still reaches it because
``subprocess`` is a shared module singleton (patching ``Popen`` on it is global).

The ledger-first removal helper used by ``delete_repo`` and the Neo4j writer
factory used by ``core_symbol_counts`` are resolved through the ``repos``
namespace at call time (``repos._*``) so the test patch surface
``src.web_ui.routes.repos._*`` keeps working.
"""
import logging
from pathlib import Path

import psycopg2.errors
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from src.db.audit import audit_action
from src.db.exceptions import (
    CloneDirConflictError,
    ProfileNotFoundError,
    ProfileVisibilityError,
)
from src.web_ui._json import _json_safe
from src.web_ui.auth import (
    is_admin_session,
    read_access_allowed,
    require_authenticated,
    resolve_read_scope,
    resolve_tenant_scope_web,
    tenant_write_allowed,
)

_logger = logging.getLogger(__name__)
router = APIRouter()

# Retry-After (seconds) on a 409 "lock busy" removal: a reconcile or git
# operation typically finishes within a minute.
_RETRY_AFTER_SECONDS = "60"

# The most repositories one batch add registers.
_MAX_BATCH_REPOS = 50


class AddRepoBody(BaseModel):
    profile: str
    url: str
    branch: str
    # local_path is server-managed: always derived via default_clone_dir(profile, url).
    # Any client-supplied local_path field is silently ignored (WI-G).
    ssh_key_id: str = ""


class AddReposRow(BaseModel):
    url: str
    # Null or blank: the request's ``branch``.
    branch: str | None = None


class AddReposBody(BaseModel):
    repos: list[AddReposRow] = Field(min_length=1, max_length=_MAX_BATCH_REPOS)
    branch: str | None = None
    ssh_key_id: str | None = None


class _RepoRefused(Exception):
    """A repository was not added: nothing of it is stored.

    ``status`` is the batch row's status (``duplicate`` / ``invalid`` /
    ``error``), ``http_status`` the single add's answer.
    """

    def __init__(self, status: str, http_status: int, message: str):
        super().__init__(message)
        self.status = status
        self.http_status = http_status
        self.message = message


def _require_write_scope(request: Request, tenant_id: int | None) -> None:
    """403 unless the session may write to a resource of *tenant_id* (ADR-0038 D9:
    ``tenant_write_allowed`` is stricter than is_in_scope)."""
    if not tenant_write_allowed(resolve_tenant_scope_web(request), tenant_id):
        raise HTTPException(
            status_code=403,
            detail="Write access denied: outside your tenant scope",
        )


def _ssh_key_for(
    request: Request, requested: str | None, urls: list[str]
) -> tuple[int | None, str | None]:
    """The SSH key the SSH urls among *urls* are added with: ``(key id, None)``,
    or ``(None, why none can be added)``. ``(None, None)`` without an SSH url.

    SSH key selection is NOT a free-form user choice. The deployment uses a
    single shared admin-managed access keypair: the admin publishes its PUBLIC
    key and every user adds that public key to their own git host - users never
    select or install a private key in OSM (only the server-side cloner ever
    decrypts it). An admin may still target a specific stored key explicitly
    (key-management surface); a non-admin's client-supplied ssh_key_id is
    IGNORED and the shared key is resolved server-side. This closes the
    cross-tenant arbitrary-key-selection hole (code review #183, ADR-0034) - a
    tenant member can not clone via someone else's key.

    Raises:
        _RepoRefused: an admin named a key that does not exist (400).
    """
    from src.git_utils import is_ssh_url

    if not any(is_ssh_url(url) for url in urls):
        return None, None

    from src.db.pg import auth_store

    if is_admin_session(request):
        raw = (requested or "").strip()
        if not raw.isdecimal():
            return None, "SSH URL requires an SSH key. Select one from the dropdown."
        if auth_store().get_ssh_key_by_id(int(raw)) is None:
            raise _RepoRefused(
                "invalid", 400,
                f"SSH key {raw} does not exist. Select one from the dropdown.",
            )
        return int(raw), None

    shared_keys = auth_store().list_ssh_keys()  # access_key rows, ordered by id
    if not shared_keys:
        return None, (
            "No shared SSH key configured. Ask an admin to set up an "
            "SSH key, then add its public key to your git host."
        )
    return shared_keys[0]["id"], None


def _register_repo(
    profile: dict, url: str, branch: str, ssh_key: tuple[int | None, str | None]
) -> int:
    """Store one repository of *profile*, not yet cloned, and return its id.

    *profile* is the ``profiles`` row the write-scope check approved; *url* and
    *branch* are stripped; *ssh_key* is :func:`_ssh_key_for`'s answer.

    local_path is server-derived (default_clone_dir); no client path is read.

    Raises:
        _RepoRefused: nothing was stored.
    """
    from src.db.pg import repo_store
    from src.git_utils import default_clone_dir, is_ssh_url, repo_url_problem

    if not url:
        raise _RepoRefused("invalid", 400, "Repository URL is required.")
    if not branch:
        raise _RepoRefused("invalid", 400, "Branch is required.")
    problem = repo_url_problem(url)
    if problem:
        raise _RepoRefused("invalid", 400, problem)
    ssh_key_id, no_key_reason = ssh_key if is_ssh_url(url) else (None, None)
    if is_ssh_url(url) and ssh_key_id is None:
        raise _RepoRefused("invalid", 400, no_key_reason)

    try:
        return repo_store().add_repo(
            profile_id=profile["id"],
            url=url,
            branch=branch,
            local_path=str(default_clone_dir(profile["name"], url)),
            ssh_key_id=ssh_key_id,
            # clone_status is the git-clone lifecycle (manual/pending/cloned/error),
            # set by set_clone_status. Distinct from `status` (indexer lifecycle:
            # pending/running/done/error, set by update_repo_status). 'manual' at
            # the managed clone directory means "not cloned yet": the cloner, or
            # else the next index run, clones it there. `status` defaults to
            # 'pending' - freshly added, not yet indexed.
            clone_status="manual",
            # The tenant the write-scope check approved: add_repo re-reads the
            # profile under a row lock and raises ProfileVisibilityError when an
            # admin moved it to another tenant in between (TOCTOU guard).
            tenant_id=profile.get("tenant_id"),
        )
    except psycopg2.errors.UniqueViolation as e:  # (url, branch, profile_id)
        raise _RepoRefused(
            "duplicate", 409,
            f"This repository URL is already registered on branch {branch!r} "
            "in this profile.",
        ) from e
    except CloneDirConflictError as e:
        raise _RepoRefused("invalid", 409, str(e)) from e
    except ProfileNotFoundError as e:
        raise _RepoRefused("error", 404, "Profile not found.") from e
    except ProfileVisibilityError as e:
        _logger.warning("Add repo refused, profile tenant changed during the request: %s", e)
        raise _RepoRefused(
            "error", 409,
            "The profile's tenant changed while the repo was being added;"
            " nothing was added. Reload the page and try again.",
        ) from e
    except Exception as e:
        _logger.warning("Add repo to profile %s failed: %s", profile["name"], e)
        raise _RepoRefused("error", 500, "Failed to add the repository.") from e


def _refusal_response(refusal: _RepoRefused) -> JSONResponse:
    return JSONResponse(
        _json_safe({"ok": False, "error": refusal.message}),
        status_code=refusal.http_status,
    )


@router.post("/repos")
@audit_action("repo.create")
async def add_repo(
    body: AddRepoBody, request: Request, _user_id: int = Depends(require_authenticated)
):
    """Add a repo to a profile. Triggers async clone for SSH URLs; other URLs
    are cloned by the next index run.

    W2: open to authenticated non-admin users within their tenant scope.
    Non-admin may only add repos to profiles belonging to their tenant
    (shared/null profiles are admin-only; cross-tenant is 403).

    local_path is always server-derived via default_clone_dir(profile, url) -
    user-supplied local_path values are not accepted (WI-G server-managed paths).

    400: empty url or branch, a URL ``repo_url_problem`` refuses, SSH url
    without a usable key, unknown ssh_key_id.
    409: (url, branch) is already registered in the profile, or another of its
    repos uses the clone directory.
    """
    # Off the event loop: it waits for the profile row, which a deletion of the
    # profile holds until its modules are reconciled.
    return await run_in_threadpool(_add_repo, body, request)


def _add_repo(body: AddRepoBody, request: Request) -> JSONResponse:
    # Bug (i) fix: early 404 guard for both SSH and HTTPS paths (W1, ADR-0038).
    try:
        from src.db.pg import repo_store
        profiles_list = [p for p in repo_store().list_profiles() if p["name"] == body.profile]
    except Exception as e:
        _logger.warning("Add repo: could not list profiles: %s", e)
        return JSONResponse(_json_safe({"error": str(e)}), status_code=500)

    if not profiles_list:
        return JSONResponse(
            _json_safe({"error": f"Profile '{body.profile}' not found."}),
            status_code=404,
        )
    profile = profiles_list[0]
    _require_write_scope(request, profile.get("tenant_id"))

    from src.git_utils import is_ssh_url

    url = body.url.strip()
    try:
        ssh_key = _ssh_key_for(request, body.ssh_key_id, [url])
        repo_id = _register_repo(profile, url, body.branch.strip(), ssh_key)
    except _RepoRefused as e:
        return _refusal_response(e)

    if not is_ssh_url(url):
        return JSONResponse(_json_safe({"ok": True, "repo_id": repo_id}))

    from src.web_ui.helpers.subprocess_runner import spawn_cloner

    try:
        spawn_cloner(repo_id)
    except Exception as e:
        _logger.warning("Clone of new repo id=%s could not be started: %s", repo_id, e)
        return JSONResponse(
            _json_safe({
                "ok": False,
                "repo_id": repo_id,
                "error": "The repository was added, but its clone could not be started.",
            }),
            status_code=500,
        )
    return JSONResponse(_json_safe({
        "ok": True,
        "repo_id": repo_id,
        "clone_status": "pending",
    }))


@router.post("/profiles/{profile_id}/repos")
@audit_action("repo.create", target_param="profile_id")
async def add_repos(
    profile_id: int,
    body: AddReposBody,
    request: Request,
    _user_id: int = Depends(require_authenticated),
):
    """Add up to ``_MAX_BATCH_REPOS`` repos to one profile.

    Each row follows the rules of ``add_repo`` and is independent of the
    others: a refused row does not stop the rest. A row's own ``branch`` wins
    over the request's ``branch``.

    No clone is started: every added row is ``clone_status`` 'manual' and the
    profile's next index run clones it, one checkout per run worker. (A cloner
    per row would hold the git locks the index run then waits for.)

    Response 200: ``{"ok", "profile_id", "added", "skipped", "results"}``;
    ``results`` holds one ``{"url", "branch", "status", "repo_id",
    "clone_status", "error"}`` per row, in request order, ``url`` and
    ``branch`` as they are stored (stripped, branch resolved). ``status``:
    ``added``, ``duplicate`` ((url, branch) already in the profile or given
    earlier in this request), ``invalid`` (the caller can fix it) or ``error``.

    Refused as a whole, nothing added: 404 unknown profile, 403 outside the
    write scope, 400 unknown ssh_key_id, 422 body shape or row count.
    """
    # Off the event loop: up to _MAX_BATCH_REPOS synchronous transactions, each
    # waiting for the profile row.
    return await run_in_threadpool(_add_repos, profile_id, body, request)


def _add_repos(profile_id: int, body: AddReposBody, request: Request) -> JSONResponse:
    try:
        from src.db.pg import repo_store

        profile = repo_store().get_profile_by_id(profile_id)
    except Exception as e:
        _logger.warning("Add repos: could not read profile %s: %s", profile_id, e)
        return JSONResponse(
            _json_safe({"ok": False, "error": "Failed to read the profile."}),
            status_code=500,
        )
    if profile is None:
        return JSONResponse(_json_safe({"error": "Profile not found."}), status_code=404)
    _require_write_scope(request, profile.get("tenant_id"))

    default_branch = (body.branch or "").strip()
    rows = [
        (row.url.strip(), (row.branch or "").strip() or default_branch)
        for row in body.repos
    ]
    try:
        ssh_key = _ssh_key_for(request, body.ssh_key_id, [url for url, _ in rows])
    except _RepoRefused as e:
        return _refusal_response(e)

    results: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for url, branch in rows:
        result = {
            "url": url, "branch": branch, "status": "added",
            "repo_id": None, "clone_status": None, "error": None,
        }
        try:
            if url and branch:
                if (url, branch) in seen:
                    raise _RepoRefused(
                        "duplicate", 409, "Given earlier in this request.",
                    )
                seen.add((url, branch))
            repo_id = _register_repo(profile, url, branch, ssh_key)
            result.update(repo_id=repo_id, clone_status="manual")
        except _RepoRefused as e:
            result.update(status=e.status, error=e.message)
        results.append(result)

    added_ids = [r["repo_id"] for r in results if r["status"] == "added"]
    skipped = len(results) - len(added_ids)
    request.state.audit_detail.update(
        {"added": len(added_ids), "skipped": skipped, "repo_ids": added_ids}
    )
    return JSONResponse(_json_safe({
        "ok": True,
        "profile_id": profile_id,
        "added": len(added_ids),
        "skipped": skipped,
        "results": results,
    }))


@router.get("/ssh-keys-list")
async def ssh_keys_list(request: Request, _user_id: int = Depends(require_authenticated)):
    """Return JSON array of SSH key pairs (id + name) for dropdowns.

    Security (IDOR sweep #237): SSH key names are admin-managed and globally shared
    (no per-tenant rows), but revealing them to unauthenticated callers is unnecessary.
    Require authentication — non-admin users legitimately need the list to attach keys
    to their repos, so admin-only would be too restrictive.
    """
    try:
        from src.db.pg import auth_store

        keys = auth_store().list_ssh_keys()
    except Exception as e:
        return JSONResponse(_json_safe({"error": str(e)}), status_code=503)
    return JSONResponse(_json_safe([{"id": k["id"], "name": k["name"]} for k in keys]))


class UpdateRepoBody(BaseModel):
    url: str | None = None
    branch: str | None = None
    # ssh_key_id: None = do not change; use clear_ssh_key=True to set NULL explicitly.
    ssh_key_id: int | None = None
    clear_ssh_key: bool = False
    # local_path is server-managed and cannot be changed via PATCH (WI-G).
    # Any client-supplied local_path is silently ignored.


@router.patch("/repos/{repo_id}")
@audit_action("repo.update", target_param="repo_id")
async def update_repo(
    repo_id: int,
    body: UpdateRepoBody,
    request: Request,
    _user_id: int = Depends(require_authenticated),
):
    """Update URL / branch / SSH key of an existing repo.

    W2: open to authenticated non-admin users within their tenant scope.
    Non-admin may only patch repos belonging to their tenant (shared/null is admin-only).

    The next index run (or clone-all, for a URL) brings the checkout to the edited
    URL and branch: another URL is cloned anew, another branch is fetched into
    the clone. Either clears head_sha, so that run indexes the repository in
    full; an edit of the SSH key alone keeps it.

    local_path is server-managed and cannot be changed via this endpoint (WI-G).

    ``url`` and ``branch`` are stored stripped. 400: a URL ``repo_url_problem``
    refuses, or an empty branch. 409: (url, branch) is already registered in the
    profile, or the new URL would be cloned into another repo's directory.
    """
    # Off the event loop: another URL waits for the profile row, like add_repo.
    return await run_in_threadpool(_update_repo, repo_id, body, request)


def _update_repo(repo_id: int, body: UpdateRepoBody, request: Request) -> JSONResponse:
    from src.git_utils import is_ssh_url, repo_url_problem

    try:
        from src.db.exceptions import RepoConflictError, RepoNotFoundError
        from src.db.pg import repo_store

        # SSH URL validation: if the effective URL is SSH, a key must be set.
        # Resolve effective URL (may come from body or from existing row).
        existing = repo_store().get_repo_by_id(repo_id)
        if existing is None:
            return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)

        # W2: write-scope check on repo's tenant_id
        scope = resolve_tenant_scope_web(request)
        if not tenant_write_allowed(scope, existing.get("tenant_id")):
            raise HTTPException(
                status_code=403,
                detail="Write access denied: outside your tenant scope",
            )

        # Capture before-snapshot for forensic audit detail (non-sensitive fields only)
        try:
            request.state.audit_detail["before"] = {
                "url": existing.get("url"),
                "branch": existing.get("branch"),
                "ssh_key_id": existing.get("ssh_key_id"),
            }
        except Exception:
            pass

        url = body.url.strip() if body.url is not None else None
        branch = body.branch.strip() if body.branch is not None else None
        # The URL already stored was judged when it was registered, and is again
        # before OSM clones or fetches it.
        edited = url is not None and url != existing["url"]
        problem = repo_url_problem(url) if edited else None
        if branch == "":
            problem = "Branch is required."
        if problem:
            return JSONResponse(_json_safe({"error": problem}), status_code=400)

        effective_url = url if url is not None else existing["url"]

        # SSH key is server-managed for non-admins (ADR-0038 D13): a non-admin's
        # client-supplied ssh_key_id / clear_ssh_key is IGNORED so they cannot point
        # a repo at an arbitrary stored key — e.g. another tenant's deploy_key that
        # list_ssh_keys() deliberately hides. This mirrors the add_repo guard above
        # and closes the same cross-tenant arbitrary-key-selection hole on the PATCH
        # path (code review #183). An admin may still target a specific stored key.
        if is_admin_session(request):
            patch_ssh_key_id = body.ssh_key_id
            patch_clear_ssh_key = body.clear_ssh_key
        else:
            patch_ssh_key_id = None  # preserve existing key; non-admin cannot change it
            patch_clear_ssh_key = False
            if is_ssh_url(effective_url) and (edited or not existing.get("ssh_key_id")):
                # The repo has no key yet, or its URL changes: the key is the
                # shared admin-managed access key, resolved server-side exactly
                # like add_repo. A key an admin chose for the previous URL is
                # never carried to a URL a non-admin names.
                from src.db.pg import auth_store

                shared_keys = auth_store().list_ssh_keys()  # access_key rows, ordered by id
                if not shared_keys:
                    return JSONResponse(
                        _json_safe({
                            "error": "No shared SSH key configured. Ask an admin to set up "
                                     "an SSH key, then add its public key to your git host.",
                        }),
                        status_code=400,
                    )
                if existing.get("ssh_key_id") != shared_keys[0]["id"]:
                    patch_ssh_key_id = shared_keys[0]["id"]

        effective_ssh_key_id = existing.get("ssh_key_id")
        if patch_clear_ssh_key:
            effective_ssh_key_id = None
        elif patch_ssh_key_id is not None:
            effective_ssh_key_id = patch_ssh_key_id

        if is_ssh_url(effective_url) and not effective_ssh_key_id:
            return JSONResponse(
                _json_safe(
                    {"error": "SSH URL requires an SSH key. Provide ssh_key_id or select one."}
                ),
                status_code=400,
            )

        # local_path is NOT passed — server-managed only (WI-G)
        updated_fields = repo_store().update_repo(
            repo_id,
            url=url,
            branch=branch,
            ssh_key_id=patch_ssh_key_id,
            clear_ssh_key=patch_clear_ssh_key,
        )

        # Capture after-snapshot — only fields that changed (resolved values, not the
        # raw client request, so the audit row reflects what actually changed).
        try:
            after: dict = {}
            if url is not None:
                after["url"] = url
            if branch is not None:
                after["branch"] = branch
            if patch_clear_ssh_key:
                after["ssh_key_id"] = None
            elif patch_ssh_key_id is not None:
                after["ssh_key_id"] = patch_ssh_key_id
            request.state.audit_detail["after"] = after
            request.state.audit_detail["updated_fields"] = updated_fields
        except Exception:
            pass

    except HTTPException:
        raise  # W2: re-raise 403 scope denials before generic catch
    except RepoNotFoundError:
        return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)
    except RepoConflictError as e:
        _logger.warning("Update repo %s conflict: %s", repo_id, e)
        return JSONResponse(_json_safe({"error": str(e)}), status_code=409)
    except Exception as e:
        _logger.warning("Update repo %s failed: %s", repo_id, e)
        return JSONResponse(_json_safe({"error": str(e)}), status_code=500)

    return JSONResponse(_json_safe({
        "ok": True,
        "repo_id": repo_id,
        "updated_fields": updated_fields,
    }))


@router.delete("/repos/{repo_id}")
@audit_action("repo.delete", target_param="repo_id")
async def delete_repo(
    request: Request, repo_id: int, _user_id: int = Depends(require_authenticated)
):
    """Delete a single repo, reconciling its modules through the ledger first.

    W2: open to authenticated non-admin users within their tenant scope.
    Non-admin may only delete repos belonging to their tenant (shared/null is admin-only).

    ADR-0056 (review H3): the repo's ledger rows are flagged ``repo_removed``
    and its modules decided under the per-repo and per-version locks BEFORE
    the repos row is deleted: a module another repo still ships keeps its
    node (ownership moves to the survivor); a module nobody else ships is
    retired with its subtree and this profile's embeddings. The ledger history
    survives the delete (``repo_id`` NULL). 409 when an index run of the
    profile, a git operation on the repo or a lifecycle reconcile of its
    version holds a lock past ``WEBUI_LIFECYCLE_LOCK_WAIT_SECONDS``; nothing is
    changed in that case.
    """
    # Resolve the removal helper through the repos namespace at call time so the
    # test patch surface (src.web_ui.routes.repos._*) keeps working.
    from src.web_ui.routes import repos

    try:
        from src.db.pg import get_pool, repo_store
        from src.indexer.pipeline import indexer_is_running

        repo = repo_store().get_repo_by_id(repo_id)
        if repo is None:
            return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)

        # W2: write-scope check on repo's tenant_id
        scope = resolve_tenant_scope_web(request)
        if not tenant_write_allowed(scope, repo.get("tenant_id")):
            raise HTTPException(
                status_code=403,
                detail="Write access denied: outside your tenant scope",
            )

        profile_name = repo["profile_name"]
        basename = Path(repo["local_path"]).name

        # Fast guard; the removal itself takes the profile lock race-free.
        with get_pool().checkout() as conn:
            running = indexer_is_running(conn, profile_name)
        if running:
            return JSONResponse(
                _json_safe(
                    {"error": f"Cannot delete: indexer running for profile {profile_name}"}
                ),
                status_code=409,
            )

        _deleted, summary = await run_in_threadpool(
            repos._remove_repos_through_ledger,
            [repo],
            profile_name=profile_name,
            pg_delete=lambda: repo_store().delete_repo(repo_id),
        )

    except HTTPException:
        raise  # W2: re-raise 403 scope denials before generic catch
    except repos.RemovalBusy as e:
        return JSONResponse(
            _json_safe({"error": str(e)}),
            status_code=409,
            headers={"Retry-After": _RETRY_AFTER_SECONDS},
        )
    except Exception as e:
        if isinstance(e, ValueError) and repo_store().get_repo_by_id(repo_id) is None:
            # Deleted by somebody else, or with its profile, while this waited.
            return JSONResponse(_json_safe({"error": "Repo not found."}), status_code=404)
        _logger.warning("Delete repo %s failed: %s", repo_id, e)
        return JSONResponse(_json_safe({"error": f"Delete failed: {e}"}), status_code=500)

    return JSONResponse(_json_safe({
        "ok": True,
        "basename": basename,
        **repos._redact_removal_summary(summary, is_admin=is_admin_session(request)),
    }))


@router.get("/repos/{repo_id}/core-symbol-counts")
async def core_symbol_counts(request: Request, repo_id: int):
    """Return CoreSymbol counts per version for a single repo.

    Queries Neo4j for all :CoreSymbol nodes grouped by ``odoo_version``.
    The version(s) relevant to this repo come from its profile.  We return
    counts for every version present in the graph so the UI can show zero-
    vs-nonzero status badges.

    JSON response: ``{"counts": {"17.0": 1234}}``; ``{"17.0": 0}`` when the graph
    answered and the repo's version has no CoreSymbol.

    Returns 404 when the repo is not found or out-of-scope (no oracle).
    Returns 503 when Postgres / repo-lookup fails.
    Returns 200 with an empty ``counts`` dict only when the graph did not
    answer: Neo4j unavailable or the query failed (graceful degradation - no
    503 on graph errors).

    Security (IDOR sweep #237): repos.tenant_id scopes visibility.
    """
    # Resolve _get_neo4j_writer through the repos namespace at call time so the
    # test patch surface (src.web_ui.routes.repos._get_neo4j_writer) keeps working.
    from src.web_ui.routes import repos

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

    odoo_version: str | None = repo.get("odoo_version")

    try:
        writer = repos._get_neo4j_writer()
        if writer is None:
            return JSONResponse(_json_safe({"counts": {}}))
        try:
            with writer.driver.session() as session:
                if odoo_version:
                    # Fast path: only count for the repo's own version. No
                    # grouping key: a bare aggregate returns one row (0) when
                    # nothing matches, a grouped one returns none.
                    result = session.run(
                        "MATCH (cs:CoreSymbol {odoo_version: $v}) "
                        "RETURN COUNT(cs) AS cnt",
                        v=odoo_version,
                    )
                    counts = {odoo_version: row["cnt"] for row in result}
                else:
                    # Fallback: group all versions (repo has no version attached)
                    result = session.run(
                        "MATCH (cs:CoreSymbol) "
                        "RETURN cs.odoo_version AS version, COUNT(cs) AS cnt "
                        "ORDER BY toFloat(version)"
                    )
                    counts = {row["version"]: row["cnt"] for row in result}
        finally:
            try:
                writer.close()
            except Exception:
                pass
    except Exception as e:
        _logger.warning("core_symbol_counts Neo4j query failed for repo %s: %s", repo_id, e)
        return JSONResponse(_json_safe({"counts": {}}))

    return JSONResponse(_json_safe({"counts": counts}))
