# SPDX-License-Identifier: AGPL-3.0-or-later
# src/db/exceptions.py
"""Typed exceptions for profile validation errors.

These exceptions carry HTTP-semantic meaning so that route handlers can
distinguish 404 (not found) from 422 (unprocessable entity) without
string-matching generic ValueError messages.
"""


class ProfileNotFoundError(KeyError):
    """Raised when a referenced profile ID does not exist in the database."""


class ProfileCycleError(ValueError):
    """Raised when setting a parent would create a cycle in the profile hierarchy."""


class ProfileVersionMismatchError(ValueError):
    """Raised when child and parent profiles have different odoo_version values."""


class ProfileNameConflictError(ValueError):
    """Raised when a profile name already exists (UNIQUE constraint violation)."""


class ProfileVisibilityError(ValueError):
    """Raised when a profile would be MORE visible than its parent profile.

    The invariant (RepoStore, #385): a child of a tenant-private
    profile must belong to that same tenant; a child of a shared profile may
    be shared or private to any tenant. Also raised when a repo's tenant would
    differ from its profile's tenant (``repos.tenant_id`` follows the profile).

    HTTP mapping: 422 Unprocessable Entity.
    """


class ProfileTenantRequiredError(ValueError):
    """Raised when a profile is created without a tenant and without an explicit
    ``shared`` choice, and no private parent supplies the tenant (fail-closed:
    a forgotten tenant must never silently publish a profile to every key).

    HTTP mapping: 422 Unprocessable Entity.
    """


class ProfileInputError(ValueError):
    """Raised when a profile name or Odoo version does not match the accepted format.

    HTTP mapping: 422 Unprocessable Entity.
    """


class ProfileHasChildrenError(ValueError):
    """Raised when a profile cannot be deleted because other profiles inherit
    from it (``profiles.parent_profile_id`` is ``ON DELETE RESTRICT``).

    ``children`` holds their names, sorted.

    HTTP mapping: 409 Conflict.
    """

    def __init__(self, profile_name: str, children: list[str]):
        super().__init__(
            f"Cannot delete profile {profile_name!r}: it is the parent of "
            f"{', '.join(children)}. Change their parent, or delete them, first."
        )
        self.children = children


class RepoNotFoundError(KeyError):
    """Raised when a referenced repo ID does not exist in the database."""


class RepoConflictError(ValueError):
    """Raised when a repo update would violate the UNIQUE(url, branch, profile_id) constraint."""


class CloneDirConflictError(RepoConflictError):
    """Raised when a repo would use the clone directory of another repo of its
    profile: two repos on one checkout would index and reset each other.

    ``url`` / ``branch`` name the repo that already uses the directory.

    HTTP mapping: 409 Conflict.
    """

    def __init__(self, url: str, branch: str):
        super().__init__(
            f"Another repository of this profile already uses this clone directory: "
            f"{url} (branch {branch}). A profile holds one repository per clone directory."
        )
        self.url = url
        self.branch = branch


class ProfileIndexedError(ValueError):
    """Raised when a profile has indexed repos and the requested field change would
    invalidate their Neo4j data (name or version change requires full re-index).

    HTTP mapping: 409 Conflict.
    """


class PoolNotInitializedError(RuntimeError):
    """Raised by `src.db.pg.get_pool()` when the module-level pool singleton
    has not been initialised yet (e.g. lifespan handler hasn't run, or PG was
    unreachable at startup and the background retry hasn't recovered).

    Inherits from RuntimeError so existing `except RuntimeError` paths keep
    working — but allows downstream callers (notably AuthMiddleware) to
    narrow their except to THIS specific failure instead of swallowing every
    unrelated RuntimeError (config errors, version checks, etc.).

    HTTP mapping: 503 Service Unavailable + Retry-After header.
    """


class LifecycleLockTimeout(RuntimeError):
    """Raised when the per-version ``retire:<odoo_version>`` ledger lock could not be
    acquired within the wait budget (``RETIRE_LOCK_WAIT_SECONDS``, ADR-0056).

    The holder is a lifecycle reconcile of the same Odoo version (or a stuck
    session). Callers treat it like any transient indexer failure: the repo is
    not marked synced, so the next run re-evaluates it.
    """
