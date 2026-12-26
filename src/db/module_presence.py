# SPDX-License-Identifier: AGPL-3.0-or-later
# src/db/module_presence.py
"""Module lifecycle ledger store - SSOT of module presence per repo (ADR-0056).

One ``module_presence`` row per ``(repo_id, name)`` records whether that repo
currently ships the module (``present``), ships a manifest that is not indexed
(``excluded``: ``installable_false`` / ``license_skip`` / ``unparseable``), or
no longer ships it (``retired``: ``absent`` / ``repo_removed`` /
``orphan_sweep``). Retired rows are history and are never deleted.

Two-phase contract (review amendment C1)
----------------------------------------
Observation and retirement are committed separately:

1. :meth:`ModulePresenceStore.diff` is read-only. It classifies a scan against
   the ledger and writes nothing.
2. :meth:`ModulePresenceStore.commit_observed` upserts the ``present`` /
   ``excluded`` rows of a scan. It never retires anything.
3. Names the scan no longer sees are only flagged with
   :meth:`ModulePresenceStore.mark_retire_pending`; the row stays
   ``present``/``excluded`` and the flag survives across runs until the
   retirement is executed.
4. :meth:`ModulePresenceStore.commit_retired` flips a row to ``retired`` and
   must be called only AFTER the graph and embedding delete (or ownership drop)
   for that name succeeded. A gate trip, ``--no-retire`` or a crash therefore
   leaves the row pending, and the next run re-evaluates it.

Allowed row transitions::

    (no row)          -> present | excluded        commit_observed
    present           -> excluded                  commit_observed
    excluded          -> present | excluded        commit_observed (reason may change)
    present|excluded  -> retire_pending=true       mark_retire_pending / mark_repo_removed
    retire_pending    -> retire_pending=false      commit_observed (name seen again)
    present|excluded  -> retired                   commit_retired (pending or not)
    retired           -> present | excluded        commit_observed (resurrection:
                                                   resurrection_count += 1, removing
                                                   commit / successor / reasons cleared)
    retired           -> retired                   no-op (commit_retired returns False)

Locking (review amendment H2b)
------------------------------
Every ledger write for an Odoo version runs under the session-level advisory
lock ``retire:<odoo_version>`` (:func:`retire_lock_id`), waited for up to
``RETIRE_LOCK_WAIT_SECONDS``. The per-version reconcile holds it through
:meth:`ModulePresenceStore.version_lock` and MUST pass the yielded connection
as ``conn=`` to every store call it makes while holding it: the lock is
re-entrant only within the same database session, so a call that checks out a
different connection would wait on the caller's own lock until it times out.

Connections
-----------
Every method takes an optional ``conn``. Omitted, a pooled connection is
checked out and the write runs in its own transaction. Given an autocommit
connection, the method runs its own transaction on it. Given a connection in
manual-transaction mode (``autocommit=False``), the method joins the caller's
transaction and does not commit; such a caller should hold
:meth:`ModulePresenceStore.version_lock` around its whole transaction, because a
method's own lock hold ends when the method returns, before the caller commits.

This module is part of the DB layer: it must not import ``src.indexer`` or
``src.mcp``. The indexer maps its registry scan onto :class:`ObservedModule`.
"""
from __future__ import annotations

import logging
from collections.abc import Generator, Iterable, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from psycopg2.extras import RealDictCursor, execute_values

from src.constants import RETIRE_LOCK_WAIT_SECONDS
from src.db._types import PgConn
from src.db.exceptions import LifecycleLockTimeout, RepoNotFoundError
from src.db.pg import PgPool, advisory_lock, advisory_lock_id

ObservedState = Literal["present", "excluded"]
ExclusionReason = Literal["installable_false", "license_skip", "unparseable"]
RetireReason = Literal["absent", "repo_removed", "orphan_sweep"]
SuccessorSource = Literal["git_rename", "git_merge", "old_technical_name"]

EXCLUSION_REASONS: frozenset[str] = frozenset(
    {"installable_false", "license_skip", "unparseable"}
)
RETIRE_REASONS: frozenset[str] = frozenset({"absent", "repo_removed", "orphan_sweep"})
SUCCESSOR_SOURCES: frozenset[str] = frozenset({"git_rename", "git_merge", "old_technical_name"})
# Added by migration 0006 (#380 item 3). Until it is applied the CHECK rejects
# it; the store then drops such a successor (logged) instead of failing the
# whole retirement transaction - the successor backfill restores it.
SUCCESSOR_GIT_MERGE = "git_merge"

logger = logging.getLogger(__name__)

_RETIRE_LOCK_NAMESPACE = "osm-retire:"


def retire_lock_id(odoo_version: str) -> int:
    """Advisory lock id of the per-version ledger lock ``retire:<odoo_version>``."""
    return advisory_lock_id(f"{_RETIRE_LOCK_NAMESPACE}{odoo_version}")


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ObservedModule:
    """One module directory as the registry resolved it for a repo scan.

    ``name`` must be unique within one scan: the registry picks the winner
    among same-name manifests inside the repo and passes the losers'
    repo-relative module paths as ``shadowed_paths`` (the posbox
    ``point_of_sale`` stub beside the real module, odoo12-18).
    """

    name: str
    path: str
    manifest_file: str
    state: ObservedState = "present"
    exclusion_reason: ExclusionReason | None = None
    version_raw: str | None = None
    version_mismatch: bool = False
    shadowed_paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("ObservedModule.name must be non-empty")
        if self.state == "present":
            if self.exclusion_reason is not None:
                raise ValueError(
                    f"{self.name}: a present module carries no exclusion_reason"
                )
        elif self.state == "excluded":
            if self.exclusion_reason not in EXCLUSION_REASONS:
                raise ValueError(
                    f"{self.name}: excluded needs exclusion_reason in "
                    f"{sorted(EXCLUSION_REASONS)}, got {self.exclusion_reason!r}"
                )
        else:
            raise ValueError(
                f"{self.name}: observed state must be 'present' or 'excluded', "
                f"got {self.state!r}"
            )
        object.__setattr__(self, "shadowed_paths", tuple(self.shadowed_paths))


@dataclass(frozen=True)
class RetireEvidence:
    """The commit that removed a module's manifest (``git log -1 --diff-filter=D``)."""

    sha: str | None = None
    date: datetime | str | None = None
    subject: str | None = None


@dataclass(frozen=True)
class Successor:
    """Where a retired module went. Never inferred from similarity or subjects."""

    names: tuple[str, ...]
    source: SuccessorSource

    def __post_init__(self) -> None:
        names = tuple(n for n in self.names if n)
        if not names:
            raise ValueError("Successor.names must contain at least one name")
        if self.source not in SUCCESSOR_SOURCES:
            raise ValueError(
                f"Successor.source must be one of {sorted(SUCCESSOR_SOURCES)}, "
                f"got {self.source!r}"
            )
        object.__setattr__(self, "names", names)


@dataclass(frozen=True)
class PresenceDiff:
    """Read-only classification of one repo scan against the ledger.

    Every observed name lands in exactly one of ``added``, ``resurrected``,
    ``became_present``, ``became_excluded``, ``reason_changed`` or
    ``unchanged``. Every non-retired ledger row the scan did not observe lands
    in ``absent`` (mapped to its current state), whether or not it is
    already ``retire_pending``.
    """

    repo_id: int
    presence_head_sha: str | None
    never_synced: bool
    n_present_before: int
    added: tuple[str, ...] = ()
    resurrected: tuple[str, ...] = ()
    became_present: tuple[str, ...] = ()
    became_excluded: Mapping[str, str] = field(default_factory=dict)
    reason_changed: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    unchanged: tuple[str, ...] = ()
    moved: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    absent: Mapping[str, str] = field(default_factory=dict)
    already_pending: tuple[str, ...] = ()
    pending_cleared: tuple[str, ...] = ()

    @property
    def absent_from_present(self) -> tuple[str, ...]:
        """Names that were ``present`` and are gone from the scan (G-B numerator)."""
        return tuple(sorted(n for n, s in self.absent.items() if s == "present"))

    @property
    def unparseable_from_present(self) -> tuple[str, ...]:
        """``present -> excluded(unparseable)`` names; G-B counts them (M3)."""
        return tuple(sorted(
            n for n, r in self.became_excluded.items() if r == "unparseable"
        ))


@dataclass(frozen=True)
class CommitObservedResult:
    inserted: tuple[str, ...]
    resurrected: tuple[str, ...]
    state_changed: tuple[str, ...]
    pending_cleared: tuple[str, ...]


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_UPSERT_OBSERVED_SQL = """
INSERT INTO module_presence (
    repo_id, repo_url, repo_basename, repo_branch, profile_name, odoo_version,
    name, path, manifest_file, shadowed_paths, state, exclusion_reason,
    version_raw, version_mismatch,
    first_seen_sha, first_seen_at, last_seen_sha, last_seen_at,
    state_changed_sha, state_changed_at, updated_at
) VALUES %s
ON CONFLICT (repo_id, name) DO UPDATE SET
    repo_url         = EXCLUDED.repo_url,
    repo_basename    = EXCLUDED.repo_basename,
    repo_branch      = EXCLUDED.repo_branch,
    profile_name     = EXCLUDED.profile_name,
    odoo_version     = EXCLUDED.odoo_version,
    path             = EXCLUDED.path,
    manifest_file    = EXCLUDED.manifest_file,
    shadowed_paths   = EXCLUDED.shadowed_paths,
    version_raw      = EXCLUDED.version_raw,
    version_mismatch = EXCLUDED.version_mismatch,
    last_seen_sha    = EXCLUDED.last_seen_sha,
    last_seen_at     = EXCLUDED.last_seen_at,
    state_changed_sha = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.exclusion_reason IS DISTINCT FROM EXCLUDED.exclusion_reason
        THEN EXCLUDED.state_changed_sha ELSE module_presence.state_changed_sha END,
    state_changed_at = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.exclusion_reason IS DISTINCT FROM EXCLUDED.exclusion_reason
        THEN EXCLUDED.state_changed_at ELSE module_presence.state_changed_at END,
    resurrection_count = module_presence.resurrection_count
        + CASE WHEN module_presence.state = 'retired' THEN 1 ELSE 0 END,
    state                   = EXCLUDED.state,
    exclusion_reason        = EXCLUDED.exclusion_reason,
    retire_reason           = NULL,
    retire_pending          = FALSE,
    retire_pending_reason   = NULL,
    retire_pending_at       = NULL,
    retire_blocked_by       = NULL,
    removing_commit_sha     = NULL,
    removing_commit_date    = NULL,
    removing_commit_subject = NULL,
    successor_names         = NULL,
    successor_source        = NULL,
    needs_rewrite = CASE WHEN EXCLUDED.state = 'present'
                         THEN module_presence.needs_rewrite ELSE FALSE END,
    last_full_parse_at = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.path IS DISTINCT FROM EXCLUDED.path
        THEN NULL ELSE module_presence.last_full_parse_at END,
    last_full_parse_sha = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.path IS DISTINCT FROM EXCLUDED.path
        THEN NULL ELSE module_presence.last_full_parse_sha END,
    last_full_parse_unobserved = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.path IS DISTINCT FROM EXCLUDED.path
        THEN '{}' ELSE module_presence.last_full_parse_unobserved END,
    last_full_parse_embedded_at = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.path IS DISTINCT FROM EXCLUDED.path
        THEN NULL ELSE module_presence.last_full_parse_embedded_at END,
    last_full_parse_run = CASE
        WHEN module_presence.state IS DISTINCT FROM EXCLUDED.state
          OR module_presence.path IS DISTINCT FROM EXCLUDED.path
        THEN NULL ELSE module_presence.last_full_parse_run END,
    updated_at              = EXCLUDED.updated_at
"""

_LIFECYCLE_ROWS_SQL = """
SELECT CASE WHEN mp.name = %(name)s THEN 'self' ELSE 'predecessor' END AS relation,
       mp.*
FROM module_presence mp
WHERE (mp.name = %(name)s OR %(name)s = ANY (mp.successor_names))
  AND (%(v)s::text IS NULL OR mp.odoo_version = %(v)s::text)
  AND (%(scoped)s = FALSE OR mp.profile_name = ANY (%(allowed)s))
ORDER BY CASE WHEN mp.odoo_version ~ '^[0-9]+([.][0-9]+)?$'
              THEN mp.odoo_version::numeric END DESC NULLS LAST,
         mp.odoo_version, relation DESC, mp.repo_basename, mp.name, mp.id
"""


class ModulePresenceStore:
    """Two-phase ledger API over ``module_presence`` + the repos lifecycle columns."""

    def __init__(
        self, pool: PgPool, *, lock_wait_seconds: float = RETIRE_LOCK_WAIT_SECONDS,
    ) -> None:
        self._pool = pool
        self._lock_wait_seconds = lock_wait_seconds
        self._merge_source_ok: bool | None = None
        self._stamps_ok: bool | None = None

    def _storable_successor(
        self, conn: PgConn, name: str, successor: Successor | None,
    ) -> Successor | None:
        """*successor*, or None when it is a ``git_merge`` one the schema cannot
        store yet (migration 0006 not applied: the CHECK would abort the whole
        retirement transaction). Probed once per store from the catalog."""
        if successor is None or successor.source != SUCCESSOR_GIT_MERGE:
            return successor
        if self._merge_source_ok is None:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'ck_module_presence_successor_source' "
                    "AND conrelid = 'public.module_presence'::regclass"
                )
                row = cur.fetchone()
            self._merge_source_ok = row is None or SUCCESSOR_GIT_MERGE in str(row[0])
        if self._merge_source_ok:
            return successor
        logger.warning(
            "module_presence: merge successor %s of %r not recorded - apply "
            "migration 0006 (src.db.migrate), then run ops/backfill_successors.py",
            list(successor.names), name,
        )
        return None

    def _rewrite_stamps_ok(self, conn: PgConn) -> bool:
        """True when migration 0007 is applied (``needs_rewrite_at`` and
        ``module_presence_pending_rewrite`` exist). Probed once per store from
        the catalog; before the migration the flags are set and cleared as
        before (by name, no pending entries) and one WARNING says so."""
        if self._stamps_ok is None:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'module_presence' "
                    "AND column_name = 'needs_rewrite_at'), "
                    "to_regclass('module_presence_pending_rewrite') IS NOT NULL"
                )
                column_ok, table_ok = cur.fetchone()
            self._stamps_ok = bool(column_ok and table_ok)
            if not self._stamps_ok:
                logger.warning(
                    "module_presence: needs_rewrite_at / module_presence_pending_rewrite "
                    "missing - apply migration 0007 (src.db.migrate); until then a "
                    "needs_rewrite flag set during a run of the same repo can be "
                    "cleared, and a module without a ledger row is not flagged"
                )
        return self._stamps_ok

    # ------------------------------------------------------------------
    # Connection / transaction / lock plumbing
    # ------------------------------------------------------------------

    @contextmanager
    def _conn(self, conn: PgConn | None) -> Generator[PgConn, None, None]:
        if conn is not None:
            yield conn
            return
        with self._pool.checkout() as c:
            yield c

    @staticmethod
    @contextmanager
    def _tx(conn: PgConn) -> Generator[PgConn, None, None]:
        if not conn.autocommit:
            yield conn
            return
        conn.autocommit = False
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.autocommit = True

    @contextmanager
    def _hold_versions(
        self, conn: PgConn, versions: Iterable[str],
    ) -> Generator[None, None, None]:
        # Sorted acquisition keeps two multi-version writers deadlock-free. The
        # locks are polled (pg_try_advisory_lock), so PostgreSQL would detect
        # no deadlock: an unsorted acquirer could stall a cycle for the whole
        # wait budget (RETIRE_LOCK_WAIT_SECONDS) instead of failing at once.
        with ExitStack() as stack:
            for version in sorted(set(versions)):
                acquired = stack.enter_context(advisory_lock(
                    conn, retire_lock_id(version),
                    wait_seconds=self._lock_wait_seconds,
                ))
                if not acquired:
                    raise LifecycleLockTimeout(
                        f"ledger lock retire:{version} not acquired within "
                        f"{self._lock_wait_seconds:g}s"
                    )
            yield

    @contextmanager
    def _write(
        self, conn: PgConn | None, versions: Iterable[str],
    ) -> Generator[PgConn, None, None]:
        with self._conn(conn) as c, self._hold_versions(c, versions), self._tx(c):
            yield c

    @contextmanager
    def version_lock(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> Generator[PgConn, None, None]:
        """Hold ``retire:<odoo_version>`` and yield the connection that holds it.

        Pass the yielded connection as ``conn=`` to every store call made while
        holding the lock. Raises :class:`LifecycleLockTimeout` when the lock is
        not acquired within the wait budget.
        """
        with self._conn(conn) as c, self._hold_versions(c, [odoo_version]):
            yield c

    @staticmethod
    def _fetch_all(conn: PgConn, sql: str, params: tuple | dict = ()) -> list[dict]:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    @classmethod
    def _fetch_one(cls, conn: PgConn, sql: str, params: tuple | dict = ()) -> dict | None:
        rows = cls._fetch_all(conn, sql, params)
        return rows[0] if rows else None

    @classmethod
    def _repo_row(cls, conn: PgConn, repo_id: int) -> dict:
        row = cls._fetch_one(
            conn,
            "SELECT r.id, r.url, r.branch, r.local_path, r.head_sha, "
            "r.presence_head_sha, "
            "regexp_replace(r.local_path, '/+$', '') AS local_path_trimmed "
            "FROM repos r WHERE r.id = %s",
            (repo_id,),
        )
        if row is None:
            raise RepoNotFoundError(f"repo id={repo_id} not found")
        row["basename"] = row["local_path_trimmed"].rsplit("/", 1)[-1]
        return row

    @classmethod
    def _repo_versions(cls, conn: PgConn, repo_id: int) -> list[str]:
        rows = cls._fetch_all(
            conn,
            "SELECT DISTINCT odoo_version FROM module_presence WHERE repo_id = %s",
            (repo_id,),
        )
        return [r["odoo_version"] for r in rows]

    # ------------------------------------------------------------------
    # Phase 1: diff (read-only) + observed commit
    # ------------------------------------------------------------------

    @staticmethod
    def _index_observed(observed: Iterable[ObservedModule]) -> dict[str, ObservedModule]:
        by_name: dict[str, ObservedModule] = {}
        for obs in observed:
            if obs.name in by_name:
                raise ValueError(
                    f"module {obs.name!r} observed twice in one scan; the registry "
                    "must pass one winner per name and the rest as shadowed_paths"
                )
            by_name[obs.name] = obs
        return by_name

    def diff(
        self,
        repo_id: int,
        observed: Iterable[ObservedModule],
        *,
        conn: PgConn | None = None,
    ) -> PresenceDiff:
        """Classify a scan of *repo_id* against its ledger rows. Writes nothing."""
        by_name = self._index_observed(observed)
        with self._conn(conn) as c:
            repo = self._repo_row(c, repo_id)
            rows = self._fetch_all(
                c,
                "SELECT name, state, exclusion_reason, path, retire_pending "
                "FROM module_presence WHERE repo_id = %s",
                (repo_id,),
            )
        existing = {r["name"]: r for r in rows}

        added: list[str] = []
        resurrected: list[str] = []
        became_present: list[str] = []
        became_excluded: dict[str, str] = {}
        reason_changed: dict[str, tuple[str, str]] = {}
        unchanged: list[str] = []
        moved: dict[str, tuple[str, str]] = {}
        pending_cleared: list[str] = []

        for name in sorted(by_name):
            obs = by_name[name]
            row = existing.get(name)
            if row is None:
                added.append(name)
                continue
            if row["retire_pending"]:
                pending_cleared.append(name)
            if row["path"] != obs.path:
                moved[name] = (row["path"], obs.path)
            prev = row["state"]
            if prev == "retired":
                resurrected.append(name)
            elif prev == "present" and obs.state == "excluded":
                became_excluded[name] = obs.exclusion_reason  # type: ignore[assignment]
            elif prev == "excluded" and obs.state == "present":
                became_present.append(name)
            elif prev == "excluded" and row["exclusion_reason"] != obs.exclusion_reason:
                reason_changed[name] = (row["exclusion_reason"], obs.exclusion_reason)  # type: ignore[assignment]
            else:
                unchanged.append(name)

        absent = {
            n: r["state"]
            for n, r in sorted(existing.items())
            if r["state"] != "retired" and n not in by_name
        }
        already_pending = tuple(
            n for n in absent if existing[n]["retire_pending"]
        )
        return PresenceDiff(
            repo_id=repo_id,
            presence_head_sha=repo["presence_head_sha"],
            never_synced=repo["presence_head_sha"] is None and not existing,
            n_present_before=sum(1 for r in rows if r["state"] == "present"),
            added=tuple(added),
            resurrected=tuple(resurrected),
            became_present=tuple(became_present),
            became_excluded=became_excluded,
            reason_changed=reason_changed,
            unchanged=tuple(unchanged),
            moved=moved,
            absent=absent,
            already_pending=already_pending,
            pending_cleared=tuple(pending_cleared),
        )

    def commit_observed(
        self,
        repo_id: int,
        *,
        profile_name: str,
        odoo_version: str,
        head_sha: str,
        observed: Iterable[ObservedModule],
        observed_at: datetime | None = None,
        conn: PgConn | None = None,
    ) -> CommitObservedResult:
        """Upsert the ``present``/``excluded`` rows of one repo scan at *head_sha*.

        Never retires: names missing from *observed* keep their rows untouched
        (flag them with :meth:`mark_retire_pending`). An observed name that was
        ``retire_pending`` is un-flagged; one that was ``retired`` is resurrected
        (``resurrection_count`` += 1; removing commit, successor and reasons are
        cleared, L5). ``first_seen_*`` is set once and kept forever;
        ``state_changed_*`` moves only when the state or exclusion reason changes.
        ``needs_rewrite`` survives the upsert while the row stays ``present``.
        """
        by_name = self._index_observed(observed)
        if not profile_name:
            raise ValueError("profile_name is required")
        if not by_name:
            return CommitObservedResult((), (), (), ())
        now = observed_at or datetime.now(UTC)
        with self._conn(conn) as c:
            versions = {odoo_version, *self._repo_versions(c, repo_id)}
            with self._hold_versions(c, versions), self._tx(c):
                repo = self._repo_row(c, repo_id)
                prev = {
                    r["name"]: r
                    for r in self._fetch_all(
                        c,
                        "SELECT name, state, exclusion_reason, retire_pending "
                        "FROM module_presence WHERE repo_id = %s AND name = ANY(%s) "
                        "FOR UPDATE",
                        (repo_id, list(by_name)),
                    )
                }
                values = [
                    (
                        repo_id, repo["url"], repo["basename"], repo["branch"],
                        profile_name, odoo_version,
                        obs.name, obs.path, obs.manifest_file, list(obs.shadowed_paths),
                        obs.state, obs.exclusion_reason,
                        obs.version_raw, obs.version_mismatch,
                        head_sha, now, head_sha, now,
                        head_sha, now, now,
                    )
                    for obs in (by_name[n] for n in sorted(by_name))
                ]
                with c.cursor() as cur:
                    execute_values(cur, _UPSERT_OBSERVED_SQL, values)

        inserted, resurrected, changed, cleared = [], [], [], []
        for name in sorted(by_name):
            row = prev.get(name)
            obs = by_name[name]
            if row is None:
                inserted.append(name)
                continue
            if row["retire_pending"]:
                cleared.append(name)
            if row["state"] == "retired":
                resurrected.append(name)
            elif (row["state"], row["exclusion_reason"]) != (obs.state, obs.exclusion_reason):
                changed.append(name)
        return CommitObservedResult(
            tuple(inserted), tuple(resurrected), tuple(changed), tuple(cleared),
        )

    # ------------------------------------------------------------------
    # Phase 2: pending -> retired
    # ------------------------------------------------------------------

    def mark_retire_pending(
        self,
        repo_id: int,
        names: Iterable[str],
        reason: RetireReason = "absent",
        *,
        evidence: Mapping[str, RetireEvidence] | None = None,
        successors: Mapping[str, Successor] | None = None,
        blocked_by: str | None = None,
        conn: PgConn | None = None,
    ) -> list[str]:
        """Flag non-retired rows of *repo_id* as decided-to-retire. Returns the names flagged.

        The row keeps its ``present``/``excluded`` state (C1). The first flag
        time is kept across re-flags; the reason and ``blocked_by`` (why the
        last evaluation did not retire, e.g. a gate name) are overwritten.
        Evidence and successors, when given, are stored on the row so the
        reconcile can hand them to :meth:`commit_retired` without git access.
        Unknown or already-retired names are ignored.
        """
        if reason not in RETIRE_REASONS:
            raise ValueError(f"reason must be one of {sorted(RETIRE_REASONS)}, got {reason!r}")
        wanted = sorted(set(names))
        if not wanted:
            return []
        evidence = evidence or {}
        successors = successors or {}
        with self._conn(conn) as c:
            with self._write(c, self._repo_versions(c, repo_id)):
                rows = self._fetch_all(
                    c,
                    "UPDATE module_presence SET "
                    "retire_pending = TRUE, retire_pending_reason = %s, "
                    "retire_pending_at = COALESCE(retire_pending_at, now()), "
                    "retire_blocked_by = %s, updated_at = now() "
                    "WHERE repo_id = %s AND name = ANY(%s) AND state <> 'retired' "
                    "RETURNING name",
                    (reason, blocked_by, repo_id, wanted),
                )
                flagged = sorted(r["name"] for r in rows)
                with c.cursor() as cur:
                    for name in flagged:
                        self._store_evidence(
                            cur, repo_id, name, evidence.get(name),
                            self._storable_successor(c, name, successors.get(name)),
                        )
        return flagged

    @staticmethod
    def _store_evidence(
        cur, repo_id: int, name: str,
        evidence: RetireEvidence | None, successor: Successor | None,
    ) -> None:
        if evidence is not None:
            cur.execute(
                "UPDATE module_presence SET "
                "removing_commit_sha = COALESCE(%s, removing_commit_sha), "
                "removing_commit_date = COALESCE(%s::timestamptz, removing_commit_date), "
                "removing_commit_subject = COALESCE(%s, removing_commit_subject) "
                "WHERE repo_id = %s AND name = %s",
                (evidence.sha, evidence.date, evidence.subject, repo_id, name),
            )
        if successor is not None:
            cur.execute(
                "UPDATE module_presence SET successor_names = %s, successor_source = %s "
                "WHERE repo_id = %s AND name = %s",
                (list(successor.names), successor.source, repo_id, name),
            )

    def mark_retire_blocked(
        self, row_ids: Iterable[int], blocked_by: str | None, *, conn: PgConn | None = None,
    ) -> int:
        """Record why pending rows were not retired this run (by ledger row id)."""
        ids = sorted(set(row_ids))
        if not ids:
            return 0
        with self._conn(conn) as c:
            versions = [
                r["odoo_version"] for r in self._fetch_all(
                    c,
                    "SELECT DISTINCT odoo_version FROM module_presence WHERE id = ANY(%s)",
                    (ids,),
                )
            ]
            with self._write(c, versions):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET retire_blocked_by = %s, updated_at = now() "
                        "WHERE id = ANY(%s) AND retire_pending",
                        (blocked_by, ids),
                    )
                    return cur.rowcount

    def commit_retired(
        self,
        repo_id: int | None,
        name: str,
        *,
        reason: RetireReason | None = None,
        evidence: RetireEvidence | None = None,
        successor: Successor | None = None,
        head_sha: str | None = None,
        row_id: int | None = None,
        conn: PgConn | None = None,
    ) -> bool:
        """Flip one row to ``retired``. Call ONLY after its graph/embedding delete succeeded.

        Identity is ``(repo_id, name)``; a row whose repo was deleted
        (``repo_id`` NULL) is addressed by ``row_id`` with ``repo_id=None``.
        ``reason`` defaults to the row's pending reason, else ``absent``.
        Evidence/successor given here win; otherwise the values stored by
        :meth:`mark_retire_pending` are kept. ``head_sha`` is recorded as the
        sha at which the state was entered. Returns False when there is no such
        row or it is already retired (idempotent; history is never overwritten).
        """
        if reason is not None and reason not in RETIRE_REASONS:
            raise ValueError(f"reason must be one of {sorted(RETIRE_REASONS)}, got {reason!r}")
        if repo_id is None and row_id is None:
            raise ValueError("commit_retired needs repo_id or row_id")
        with self._conn(conn) as c:
            if repo_id is not None:
                target = self._fetch_one(
                    c,
                    "SELECT id, odoo_version FROM module_presence "
                    "WHERE repo_id = %s AND name = %s",
                    (repo_id, name),
                )
            else:
                target = self._fetch_one(
                    c,
                    "SELECT id, odoo_version FROM module_presence "
                    "WHERE id = %s AND name = %s",
                    (row_id, name),
                )
            if target is None:
                return False
            successor = self._storable_successor(c, name, successor)
            with self._write(c, [target["odoo_version"]]):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET "
                        "state = 'retired', "
                        "retire_reason = COALESCE(%s, retire_pending_reason, 'absent'), "
                        "exclusion_reason = NULL, "
                        "retire_pending = FALSE, retire_pending_reason = NULL, "
                        "retire_pending_at = NULL, retire_blocked_by = NULL, "
                        "needs_rewrite = FALSE, "
                        "state_changed_sha = %s, state_changed_at = now(), "
                        "updated_at = now() "
                        "WHERE id = %s AND state <> 'retired'",
                        (reason, head_sha, target["id"]),
                    )
                    if cur.rowcount == 0:
                        return False
                    if evidence is not None:
                        cur.execute(
                            "UPDATE module_presence SET "
                            "removing_commit_sha = COALESCE(%s, removing_commit_sha), "
                            "removing_commit_date = "
                            "COALESCE(%s::timestamptz, removing_commit_date), "
                            "removing_commit_subject = "
                            "COALESCE(%s, removing_commit_subject) "
                            "WHERE id = %s",
                            (evidence.sha, evidence.date, evidence.subject, target["id"]),
                        )
                    if successor is not None:
                        cur.execute(
                            "UPDATE module_presence SET successor_names = %s, "
                            "successor_source = %s WHERE id = %s",
                            (list(successor.names), successor.source, target["id"]),
                        )
        return True

    def mark_repo_removed(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> list[dict]:
        """Flag every non-retired row of *repo_id* ``retire_pending`` (``repo_removed``).

        Run BEFORE the repos row is deleted (H3): the reconcile then drops this
        repo's ownership / retires each name and calls :meth:`commit_retired`
        with ``reason='repo_removed'``. Rows stay readable after the repo
        delete (``repo_id`` becomes NULL). Returns ``[{id, name, odoo_version}]``.
        """
        with self._conn(conn) as c:
            with self._write(c, self._repo_versions(c, repo_id)):
                rows = self._fetch_all(
                    c,
                    "UPDATE module_presence SET "
                    "retire_pending = TRUE, retire_pending_reason = 'repo_removed', "
                    "retire_pending_at = COALESCE(retire_pending_at, now()), "
                    "retire_blocked_by = NULL, needs_rewrite = FALSE, updated_at = now() "
                    "WHERE repo_id = %s AND state <> 'retired' "
                    "RETURNING id, name, odoo_version",
                    (repo_id,),
                )
        return sorted(rows, key=lambda r: (r["odoo_version"], r["name"]))

    def pending_retirements(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> list[dict]:
        """Every ``retire_pending`` row at *odoo_version*, including rows of deleted repos."""
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                "SELECT * FROM module_presence "
                "WHERE odoo_version = %s AND retire_pending "
                "ORDER BY name, repo_basename, id",
                (odoo_version,),
            )

    # ------------------------------------------------------------------
    # Ownership (per-name guards, H5)
    # ------------------------------------------------------------------

    def other_present_owners(
        self,
        name: str,
        odoo_version: str,
        exclude_repo_id: int | None = None,
        *,
        conn: PgConn | None = None,
    ) -> list[dict]:
        """Live repos (other than *exclude_repo_id*) with a ``present`` row for the name.

        A row already ``retire_pending`` still counts: its repo has not stopped
        owning the node until its own retirement is committed.
        """
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                "SELECT mp.id, mp.repo_id, mp.repo_url, mp.repo_basename, mp.repo_branch, "
                "mp.profile_name, mp.path, mp.last_seen_sha, mp.last_seen_at, "
                "mp.retire_pending "
                "FROM module_presence mp "
                "WHERE mp.name = %s AND mp.odoo_version = %s AND mp.state = 'present' "
                "AND mp.repo_id IS NOT NULL "
                "AND (%s::integer IS NULL OR mp.repo_id <> %s::integer) "
                "ORDER BY mp.repo_id",
                (name, odoo_version, exclude_repo_id, exclude_repo_id),
            )

    def potential_owners_unsynced(
        self,
        name: str,
        odoo_version: str,
        exclude_repo_id: int | None = None,
        *,
        conn: PgConn | None = None,
    ) -> list[dict]:
        """Unsynced repos at the version that might still ship *name* (H5a).

        A repo is unsynced when ``presence_head_sha`` is NULL or differs from
        ``head_sha``. It is a potential owner when its last ledger observation
        at this version had the name ``present``/``excluded``
        (``why='had_name'``), or when it has never been synced at all
        (``why='never_synced'``: no ledger rows and no presence head).
        These are candidates: ``reconcile.PotentialOwners`` narrows a
        never-synced repo to the names its checkout actually tracks. Keys:
        repo_id, repo_url, repo_basename, repo_branch, profile_name,
        profile_version, head_sha, presence_head_sha, and why, plus the
        ``repos`` columns ``clone_ops.checkout_state`` reads.
        """
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                """
                SELECT r.id AS repo_id, r.url AS repo_url,
                       regexp_replace(regexp_replace(r.local_path, '/+$', ''), '^.*/', '')
                           AS repo_basename,
                       r.branch AS repo_branch, p.name AS profile_name,
                       p.odoo_version AS profile_version, r.head_sha,
                       r.presence_head_sha,
                       r.url, r.local_path, r.clone_status, r.last_indexed_at,
                       CASE WHEN mp.id IS NOT NULL THEN 'had_name' ELSE 'never_synced' END
                           AS why
                FROM repos r
                JOIN profiles p ON p.id = r.profile_id
                LEFT JOIN module_presence mp
                       ON mp.repo_id = r.id AND mp.name = %(name)s
                      AND mp.odoo_version = %(v)s
                      AND mp.state IN ('present', 'excluded')
                WHERE (p.odoo_version = %(v)s
                       OR EXISTS (SELECT 1 FROM module_presence x
                                   WHERE x.repo_id = r.id AND x.odoo_version = %(v)s))
                  AND (r.presence_head_sha IS NULL OR r.head_sha IS NULL
                       OR r.presence_head_sha <> r.head_sha)
                  AND (%(ex)s::integer IS NULL OR r.id <> %(ex)s::integer)
                  AND (mp.id IS NOT NULL
                       OR (r.presence_head_sha IS NULL
                           AND NOT EXISTS (SELECT 1 FROM module_presence y
                                            WHERE y.repo_id = r.id)))
                ORDER BY r.id
                """,
                {"name": name, "v": odoo_version, "ex": exclude_repo_id},
            )

    def names_owned_elsewhere(
        self,
        odoo_version: str,
        names: Iterable[str],
        exclude_repo_id: int,
        *,
        conn: PgConn | None = None,
    ) -> set[str]:
        """Names of *names* another live repo still has ``present`` at the version.

        The batched form of :meth:`other_present_owners` (a ``retire_pending``
        row still counts). The intra-module entity prune (ADR-0056 B14) skips
        such names: module children carry no repo, so one owner's re-parse
        cannot tell another owner's entities from stale ones.
        """
        wanted = sorted(set(names))
        if not wanted:
            return set()
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT name FROM module_presence "
                "WHERE odoo_version = %s AND state = 'present' AND repo_id IS NOT NULL "
                "AND repo_id <> %s AND name = ANY(%s)",
                (odoo_version, exclude_repo_id, wanted),
            )
        return {r["name"] for r in rows}

    def record_full_parses(
        self,
        repo_id: int,
        odoo_version: str,
        parses: Mapping[str, Iterable[str]],
        *,
        parsed_at: datetime,
        head_sha: str | None,
        embedded: Iterable[str] = (),
        embedded_at: datetime | None = None,
        run_token: str | None = None,
        conn: PgConn | None = None,
    ) -> int:
        """Record that repo *repo_id* parsed each name of *parses* completely.

        *embedded*: the names whose every chunk this parse (re-)embedded; they
        get ``last_full_parse_embedded_at`` = *embedded_at* (PostgreSQL time
        taken before the parse), the others NULL. *run_token* is the parse's
        run token (``last_full_parse_run``, the ``written_run`` it stamped).

        *parses* maps a name to the node families that parse did not look at
        (``ModuleParseHealth.unobserved_labels``). *parsed_at* is the start of
        the run on the Neo4j server clock: every graph child the parse wrote
        carries ``written_at`` at or after it. Only ``present`` rows of the
        repo at the version are updated. Returns the number of rows updated.
        """
        if parsed_at is None or getattr(parsed_at, "tzinfo", None) is None:
            raise ValueError(f"parsed_at must be a timezone-aware datetime (got {parsed_at!r})")
        items = sorted(parses.items())
        if not items:
            return 0
        names = [n for n, _ in items]
        unobserved = [",".join(sorted(set(u))) for _, u in items]
        emb = set(embedded) if embedded_at is not None else set()
        emb_flags = [n in emb for n in names]
        with self._conn(conn) as c, self._tx(c), c.cursor() as cur:
            cur.execute(
                """
                UPDATE module_presence mp
                   SET last_full_parse_at = %s,
                       last_full_parse_sha = %s,
                       last_full_parse_run = %s,
                       last_full_parse_unobserved = CASE WHEN u.unobserved = ''
                           THEN '{}'::text[] ELSE string_to_array(u.unobserved, ',') END,
                       last_full_parse_embedded_at = CASE WHEN u.embedded
                           THEN %s::timestamptz ELSE NULL END,
                       updated_at = now()
                  FROM unnest(%s::text[], %s::text[], %s::boolean[])
                       AS u(name, unobserved, embedded)
                 WHERE mp.repo_id = %s AND mp.odoo_version = %s
                   AND mp.name = u.name AND mp.state = 'present'
                """,
                (parsed_at, head_sha, run_token, embedded_at, names, unobserved, emb_flags,
                 repo_id, odoo_version),
            )
            return cur.rowcount

    def clear_full_parses(
        self,
        repo_id: int,
        odoo_version: str,
        names: Iterable[str],
        *,
        conn: PgConn | None = None,
    ) -> int:
        """Forget the complete-parse record of *names* (their last parse was degraded)."""
        wanted = sorted(set(names))
        if not wanted:
            return 0
        with self._conn(conn) as c, self._tx(c), c.cursor() as cur:
            cur.execute(
                "UPDATE module_presence SET last_full_parse_at = NULL, "
                "last_full_parse_sha = NULL, last_full_parse_unobserved = '{}', "
                "last_full_parse_embedded_at = NULL, last_full_parse_run = NULL, "
                "updated_at = now() "
                "WHERE repo_id = %s AND odoo_version = %s AND name = ANY(%s) "
                "AND last_full_parse_at IS NOT NULL",
                (repo_id, odoo_version, wanted),
            )
            return cur.rowcount

    def shared_module_owners(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> dict[str, list[dict]]:
        """Names at the version that two or more live repos have ``present``.

        Maps each such name to its owner rows (sorted by repo id): repo_id,
        repo_basename, profile_name, path, local_path (of the repo, None when
        unknown), presence_head_sha (the commit the repo's ledger last
        reflected, i.e. its last trusted scan), needs_rewrite, retire_pending,
        last_full_parse_at, last_full_parse_sha, last_full_parse_unobserved,
        last_full_parse_embedded_at, last_full_parse_run.
        """
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                """
                SELECT mp.name, mp.repo_id, mp.repo_basename, mp.profile_name, mp.path,
                       r.local_path, r.presence_head_sha, mp.needs_rewrite, mp.retire_pending,
                       mp.last_full_parse_at, mp.last_full_parse_sha,
                       mp.last_full_parse_unobserved, mp.last_full_parse_embedded_at,
                       mp.last_full_parse_run
                FROM module_presence mp
                LEFT JOIN repos r ON r.id = mp.repo_id
                WHERE mp.odoo_version = %(v)s AND mp.state = 'present'
                  AND mp.repo_id IS NOT NULL
                  AND mp.name IN (
                      SELECT x.name FROM module_presence x
                       WHERE x.odoo_version = %(v)s AND x.state = 'present'
                         AND x.repo_id IS NOT NULL
                       GROUP BY x.name HAVING count(DISTINCT x.repo_id) > 1
                  )
                ORDER BY mp.name, mp.repo_id
                """,
                {"v": odoo_version},
            )
        out: dict[str, list[dict]] = {}
        for r in rows:
            name = r.pop("name")
            out.setdefault(name, []).append(r)
        return out

    def shared_parse_backlog(
        self,
        repo_id: int,
        *,
        limit: int,
        exclude: Iterable[str] = (),
        conn: PgConn | None = None,
    ) -> tuple[int, list[str]]:
        """This repo's copies of shared modules that lack a complete-parse record.

        A ``present`` row of *repo_id* with no ``last_full_parse_at`` whose name
        another live repo also has ``present`` at the same version, not already
        flagged ``needs_rewrite`` and not in *exclude*. Returns ``(total,
        batch)``: the backlog size and up to *limit* names to re-parse now,
        those whose every other owner already has a record first (their
        re-parse makes the module eligible for the shared prune at once), then
        by name.
        """
        skip = sorted(set(exclude))
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                """
                SELECT mp.name,
                       bool_and(o.last_full_parse_at IS NOT NULL) AS others_ready
                FROM module_presence mp
                JOIN module_presence o
                  ON o.name = mp.name AND o.odoo_version = mp.odoo_version
                 AND o.state = 'present' AND o.repo_id IS NOT NULL
                 AND o.repo_id <> mp.repo_id
                WHERE mp.repo_id = %s AND mp.state = 'present'
                  AND mp.last_full_parse_at IS NULL AND NOT mp.needs_rewrite
                  AND NOT (mp.name = ANY(%s))
                GROUP BY mp.name
                ORDER BY others_ready DESC, mp.name
                """,
                (repo_id, skip),
            )
        names = [r["name"] for r in rows]
        return len(names), names[:max(limit, 0)]

    def excluded_co_owner_rows(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> list[dict]:
        """``excluded`` rows of live repos whose name another live repo has ``present``.

        A repo that stops indexing a module (``installable: False``, license
        policy, unparseable) while another repo still ships it: the node stays
        (the survivor owns it) but the excluded repo must leave it. Keys: id,
        repo_id, repo_basename, profile_name, name, exclusion_reason; sorted by
        name then repo id.
        """
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                """
                SELECT mp.id, mp.repo_id, mp.repo_basename, mp.profile_name, mp.name,
                       mp.exclusion_reason
                FROM module_presence mp
                WHERE mp.odoo_version = %(v)s AND mp.state = 'excluded'
                  AND mp.repo_id IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM module_presence o
                       WHERE o.odoo_version = mp.odoo_version AND o.name = mp.name
                         AND o.state = 'present' AND o.repo_id IS NOT NULL
                         AND o.repo_id <> mp.repo_id
                  )
                ORDER BY mp.name, mp.repo_id
                """,
                {"v": odoo_version},
            )

    def present_names(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> set[str]:
        """Names with at least one ``present`` row at the version (orphan-sweep input)."""
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT name FROM module_presence "
                "WHERE odoo_version = %s AND state = 'present'",
                (odoo_version,),
            )
        return {r["name"] for r in rows}

    def excluded_names(
        self,
        odoo_version: str,
        reasons: Iterable[str] = ("installable_false", "license_skip"),
        *,
        conn: PgConn | None = None,
    ) -> set[str]:
        """Names with an ``excluded`` row for one of *reasons* at the version.

        A module positively observed as not indexable (``installable: False``,
        license policy) whose node the orphan sweep removes; such removals are
        exempt from the mass gate the same way the per-repo gate exempts them.
        """
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT name FROM module_presence "
                "WHERE odoo_version = %s AND state = 'excluded' "
                "AND exclusion_reason = ANY(%s)",
                (odoo_version, sorted(set(reasons))),
            )
        return {r["name"] for r in rows}

    def present_pairs(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> set[tuple[str, str]]:
        """``(name, profile_name)`` of every ``present`` row at the version.

        The ledger half of the live ``(module, profile)`` set an embeddings
        orphan sweep keeps (M6).
        """
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT name, profile_name FROM module_presence "
                "WHERE odoo_version = %s AND state = 'present'",
                (odoo_version,),
            )
        return {(r["name"], r["profile_name"]) for r in rows}

    def present_owner_basenames(
        self, odoo_version: str, names: Iterable[str], *, conn: PgConn | None = None,
    ) -> dict[str, list[str]]:
        """``{name: sorted repo basenames}`` of the live repos with a ``present`` row.

        The ``Module.repos`` value the presence stamp writes (L6): every repo that
        ships the name, not only the stamping one. Names without a present row
        are absent from the result.
        """
        wanted = sorted(set(names))
        if not wanted:
            return {}
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT name, array_agg(DISTINCT repo_basename ORDER BY repo_basename) "
                "AS repos FROM module_presence "
                "WHERE odoo_version = %s AND state = 'present' AND repo_id IS NOT NULL "
                "AND name = ANY(%s) GROUP BY name",
                (odoo_version, wanted),
            )
        return {r["name"]: list(r["repos"]) for r in rows}

    def presence_head_sha(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> str | None:
        """``repos.presence_head_sha``: the HEAD the ledger last fully reflected."""
        with self._conn(conn) as c:
            return self._repo_row(c, repo_id)["presence_head_sha"]

    def record_orphan_retired(
        self,
        repo_id: int,
        name: str,
        *,
        profile_name: str,
        odoo_version: str,
        path: str,
        manifest_file: str,
        last_seen_sha: str,
        last_seen_at: datetime | str,
        evidence: RetireEvidence | None = None,
        successor: Successor | None = None,
        head_sha: str | None = None,
        conn: PgConn | None = None,
    ) -> bool:
        """Record a module the orphan sweep deleted as ``retired(orphan_sweep)``.

        For graph nodes the ledger never observed (indexed before ADR-0056):
        call ONLY after the delete succeeded. ``last_seen_sha`` / ``last_seen_at``
        must be a git fact about the manifest (the parent of the removing
        commit and that commit's date), not the time of the sweep. Inserts only
        when *repo_id* has no row for the name (an existing row, whatever its
        state, is history this method never overwrites). Returns True when a row
        was inserted.
        """
        if not profile_name:
            raise ValueError("profile_name is required")
        with self._conn(conn) as c:
            successor = self._storable_successor(c, name, successor)
            with self._write(c, [odoo_version]):
                repo = self._repo_row(c, repo_id)
                rows = self._fetch_all(
                    c,
                    "INSERT INTO module_presence ("
                    " repo_id, repo_url, repo_basename, repo_branch, profile_name,"
                    " odoo_version, name, path, manifest_file, state, retire_reason,"
                    " first_seen_sha, first_seen_at, last_seen_sha, last_seen_at,"
                    " state_changed_sha, state_changed_at,"
                    " removing_commit_sha, removing_commit_date, removing_commit_subject,"
                    " successor_names, successor_source, updated_at"
                    ") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'retired',"
                    " 'orphan_sweep', %s, %s::timestamptz, %s, %s::timestamptz,"
                    " %s, now(), %s, %s::timestamptz, %s, %s, %s, now()) "
                    "ON CONFLICT (repo_id, name) DO NOTHING RETURNING id",
                    (
                        repo_id, repo["url"], repo["basename"], repo["branch"],
                        profile_name, odoo_version, name, path, manifest_file,
                        last_seen_sha, last_seen_at, last_seen_sha, last_seen_at,
                        head_sha,
                        evidence.sha if evidence else None,
                        evidence.date if evidence else None,
                        evidence.subject if evidence else None,
                        list(successor.names) if successor else None,
                        successor.source if successor else None,
                    ),
                )
        return bool(rows)

    def repo_sync_state(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> list[dict]:
        """Registered repos at the version with their sync verdict (orphan attribution, H5b).

        ``synced`` is True only when ``presence_head_sha`` equals ``head_sha``.
        Keys: repo_id, profile_name, repo_url, repo_basename, head_sha,
        presence_head_sha, repo_branch, profile_version, synced
        (the branch and profile version feed the version rule of the
        reconcile's checkout evidence), plus the ``repos`` columns
        ``clone_ops.checkout_state`` reads.
        """
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                """
                SELECT r.id AS repo_id, p.name AS profile_name, r.url AS repo_url,
                       regexp_replace(regexp_replace(r.local_path, '/+$', ''), '^.*/', '')
                           AS repo_basename,
                       r.head_sha, r.presence_head_sha,
                       r.url, r.local_path, r.clone_status, r.last_indexed_at,
                       r.branch AS repo_branch, p.odoo_version AS profile_version,
                       (r.presence_head_sha IS NOT NULL
                        AND r.presence_head_sha = r.head_sha) AS synced
                FROM repos r JOIN profiles p ON p.id = r.profile_id
                WHERE p.odoo_version = %(v)s
                   OR EXISTS (SELECT 1 FROM module_presence x
                               WHERE x.repo_id = r.id AND x.odoo_version = %(v)s)
                ORDER BY p.name, r.id
                """,
                {"v": odoo_version},
            )

    # ------------------------------------------------------------------
    # needs_rewrite (M5)
    # ------------------------------------------------------------------

    def mark_needs_rewrite(
        self, repo_id: int, name: str, *, conn: PgConn | None = None,
    ) -> bool:
        """Force *name* into the surviving owner's next write set. Only ``present`` rows."""
        with self._conn(conn) as c:
            stamp = ", needs_rewrite_at = clock_timestamp()" if self._rewrite_stamps_ok(c) else ""
            with self._write(c, self._repo_versions(c, repo_id)):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET needs_rewrite = TRUE, updated_at = now()"
                        + stamp + " WHERE repo_id = %s AND name = %s AND state = 'present'",
                        (repo_id, name),
                    )
                    return cur.rowcount > 0

    _FLAG_DEPENDENTS_SQL = (
        "UPDATE module_presence SET needs_rewrite = TRUE, updated_at = now(){stamp} "
        "WHERE odoo_version = %s AND name = ANY(%s) AND state = 'present' "
        "AND repo_id IS NOT NULL AND NOT (repo_id = ANY(%s)) "
        "RETURNING repo_id, name"
    )

    # One entry per repo the walk's basename resolves to (module_presence.
    # repo_basename of a repo with rows at the version), skipped where that
    # repo already has a present row of the name (the UPDATE flagged it).
    _PENDING_INSERT_SQL = """
        INSERT INTO module_presence_pending_rewrite (odoo_version, repo_id, name, flagged_at)
        SELECT DISTINCT %s, owner.repo_id, u.n, clock_timestamp()
          FROM unnest(%s::text[], %s::text[]) AS u(b, n)
          JOIN module_presence owner
            ON owner.odoo_version = %s AND owner.repo_basename = u.b
           AND owner.repo_id IS NOT NULL
         WHERE NOT (owner.repo_id = ANY(%s))
           AND NOT EXISTS (
               SELECT 1 FROM module_presence mp
                WHERE mp.repo_id = owner.repo_id AND mp.name = u.n
                  AND mp.state = 'present')
        ON CONFLICT (odoo_version, repo_id, name)
        DO UPDATE SET flagged_at = EXCLUDED.flagged_at
    """

    def mark_dependents_needs_rewrite(
        self,
        odoo_version: str,
        names: Iterable[str],
        *,
        exclude_repo_ids: Iterable[int] = (),
        conn: PgConn | None = None,
    ) -> list[tuple[int, str]]:
        """Flag ``needs_rewrite`` on every ``present`` row of *names* at *odoo_version*.

        The direct flags of :meth:`flag_dependents` without pending entries
        (one statement under the version's ledger lock; the repos in
        *exclude_repo_ids* are skipped). Returns the flagged ``(repo_id,
        name)`` pairs, sorted (an already flagged row is included)."""
        pairs, _pending = self.flag_dependents(
            odoo_version, names, exclude_repo_ids=exclude_repo_ids, conn=conn,
        )
        return pairs

    def flag_dependents(
        self,
        odoo_version: str,
        names: Iterable[str],
        *,
        pending: Iterable[tuple[str, str]] = (),
        exclude_repo_ids: Iterable[int] = (),
        conn: PgConn | None = None,
    ) -> tuple[list[tuple[int, str]], int]:
        """Cross-repo dependency propagation (ADR-0007 W14 note 3), in ONE
        transaction and ONE hold of the version's ledger lock.

        1. Every ``present`` row of *names* at *odoo_version* outside
           *exclude_repo_ids* (the repo that just wrote) gets ``needs_rewrite``
           and ``needs_rewrite_at = clock_timestamp()`` (migration 0007).
        2. *pending*: ``(repo_basename, name)`` pairs of the walk (the Module
           node's ``repo``). Each repo with ledger rows at the version under
           that basename and no ``present`` row of the name - it wrote the
           module to the graph, its ledger commit is still to come - gets a
           pending entry its ledger commit applies
           (:meth:`apply_pending_rewrites`). Entries older than 30 days are
           purged.

        One hold matters: another repo's ``commit_observed`` (which takes the
        same lock) cannot slip between the two steps, where it would turn a
        module that step 1 could not flag (no row yet) into one step 2 skips
        (a row now exists). Returns ``(flagged pairs sorted, entries
        written)``; before migration 0007 only step 1 runs, without the stamp.
        """
        wanted = sorted(set(names))
        pairs_in = sorted({(b, n) for b, n in pending if b and n})
        if not wanted and not pairs_in:
            return [], 0
        excluded = sorted({int(i) for i in exclude_repo_ids})
        with self._conn(conn) as c:
            stamps = self._rewrite_stamps_ok(c)
            stamp = ", needs_rewrite_at = clock_timestamp()" if stamps else ""
            written = 0
            with self._write(c, [odoo_version]):
                rows: list = []
                if wanted:
                    with c.cursor(cursor_factory=RealDictCursor) as cur:
                        cur.execute(
                            self._FLAG_DEPENDENTS_SQL.format(stamp=stamp),
                            (odoo_version, wanted, excluded),
                        )
                        rows = cur.fetchall()
                if stamps and pairs_in:
                    with c.cursor() as cur:
                        cur.execute(
                            "DELETE FROM module_presence_pending_rewrite "
                            "WHERE flagged_at < now() - interval '30 days'"
                        )
                        cur.execute(
                            self._PENDING_INSERT_SQL,
                            (odoo_version, [b for b, _ in pairs_in],
                             [n for _, n in pairs_in], odoo_version, excluded),
                        )
                        written = cur.rowcount
        return sorted((int(r["repo_id"]), r["name"]) for r in rows), written

    def repo_ids_without_rows(
        self, repo_ids: Iterable[int], odoo_version: str, *, conn: PgConn | None = None,
    ) -> list[int]:
        """The ids of *repo_ids* that have no ledger row at *odoo_version* (sorted)."""
        wanted = sorted({int(i) for i in repo_ids})
        if not wanted:
            return []
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT repo_id FROM module_presence "
                "WHERE repo_id = ANY(%s) AND odoo_version = %s",
                (wanted, odoo_version),
            )
        have = {int(r["repo_id"]) for r in rows}
        return [i for i in wanted if i not in have]

    def needs_rewrite_names(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> list[str]:
        """Peek the names flagged ``needs_rewrite`` for *repo_id* (sorted, no clear)."""
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT name FROM module_presence "
                "WHERE repo_id = %s AND needs_rewrite ORDER BY name",
                (repo_id,),
            )
        return [r["name"] for r in rows]

    def needs_rewrite_snapshot(
        self, repo_id: int, odoo_versions: Iterable[str] = (), *, conn: PgConn | None = None,
    ) -> tuple[list[str], object | None]:
        """The names flagged ``needs_rewrite`` for *repo_id* and the PostgreSQL
        clock of the read: ``(names, read_at)``.

        An index run reads its flags with this at its start and hands
        *read_at* to :meth:`clear_needs_rewrite` and
        :meth:`apply_pending_rewrites` at its ledger commit, so a flag set
        while it ran is not cleared (ADR-0007 W14 note 3).

        The ledger lock is taken only when the repo has flagged names: the
        clear touches only names in the read set, so with none there is
        nothing a concurrent writer could make it clear wrongly, and the
        pending application needs only the clock (an entry stamped before it
        was written after its repo's graph write, so a re-write that follows
        the read parsed the new state). With names, they are read again
        under the lock of every version the repo has rows at plus
        *odoo_versions*: every flag writer takes that lock and commits before
        releasing it, so a flag is either visible here and stamped before
        *read_at*, or stamped after it. Most runs (no flag) therefore never
        wait for a reconcile holding the lock. Before migration 0007: no
        lock, ``read_at`` None (clear by name, as before)."""
        with self._conn(conn) as c:
            names = self.needs_rewrite_names(repo_id, conn=c)
            if not self._rewrite_stamps_ok(c):
                return names, None
            if not names:
                return [], self._fetch_one(c, "SELECT clock_timestamp() AS t")["t"]
            versions = set(self._repo_versions(c, repo_id)) | set(odoo_versions)
            with self._write(c, versions):
                names = self.needs_rewrite_names(repo_id, conn=c)
                read_at = self._fetch_one(c, "SELECT clock_timestamp() AS t")["t"]
        return names, read_at

    def clear_needs_rewrite(
        self, repo_id: int, names: Iterable[str], *, read_at=None,
        conn: PgConn | None = None,
    ) -> int:
        """Clear ``needs_rewrite`` for names whose rewrite succeeded.

        *read_at* (:meth:`needs_rewrite_snapshot`): only a flag set at or
        before that read is cleared; one set after it (another repo's
        propagation during this run, whose parse may predate the upstream
        change) survives for the next run. None: clear by name (before
        migration 0007, or a caller without a snapshot)."""
        wanted = sorted(set(names))
        if not wanted:
            return 0
        with self._conn(conn) as c:
            stamps = self._rewrite_stamps_ok(c)
            stamped = read_at is not None and stamps
            with self._write(c, self._repo_versions(c, repo_id)):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET needs_rewrite = FALSE, updated_at = now()"
                        + (", needs_rewrite_at = NULL" if stamps else "")
                        + " WHERE repo_id = %s AND name = ANY(%s) AND needs_rewrite"
                        + (
                            " AND (needs_rewrite_at IS NULL OR needs_rewrite_at <= %s)"
                            if stamped else ""
                        ),
                        (repo_id, wanted, read_at) if stamped else (repo_id, wanted),
                    )
                    return cur.rowcount

    def record_pending_rewrites(
        self, odoo_version: str, dependents: Iterable[tuple[str, str]], *,
        exclude_repo_ids: Iterable[int] = (), conn: PgConn | None = None,
    ) -> int:
        """Only step 2 of :meth:`flag_dependents` (pending entries for the
        ``(repo_basename, name)`` *dependents* without a ``present`` row).
        Returns the entries written; 0 before migration 0007."""
        return self.flag_dependents(
            odoo_version, (), pending=dependents, exclude_repo_ids=exclude_repo_ids,
            conn=conn,
        )[1]

    def apply_pending_rewrites(
        self, repo_id: int, odoo_version: str, names: Iterable[str], *,
        written: Iterable[str], read_at, conn: PgConn | None = None,
    ) -> list[str]:
        """Turn *repo_id*'s pending entries into flags.

        Called by the repo's ledger commit after its rows of *names* (the
        modules it commits ``present``) exist. An entry becomes
        ``needs_rewrite`` on the row when the flag was set after this run read
        its flags (*read_at*: the run's parse may predate the upstream change)
        or the run did not re-write the module (*written*); otherwise this
        run's parse already followed the change. The row keeps the later of
        its own stamp and the entry's. Every matched entry of this repo is
        deleted (a same-basename repo has its own). Returns the names
        flagged; [] before migration 0007 or without *read_at*."""
        wanted = sorted(set(names))
        if not wanted or read_at is None:
            return []
        rewritten = sorted(set(written))
        with self._conn(conn) as c:
            if not self._rewrite_stamps_ok(c):
                return []
            with self._write(c, [odoo_version]):
                with c.cursor() as cur:
                    cur.execute(
                        """
                        WITH hit AS (
                            DELETE FROM module_presence_pending_rewrite p
                             WHERE p.odoo_version = %s AND p.repo_id = %s
                               AND p.name = ANY(%s)
                            RETURNING p.name, p.flagged_at
                        )
                        UPDATE module_presence mp
                           SET needs_rewrite = TRUE,
                               needs_rewrite_at = GREATEST(mp.needs_rewrite_at, hit.flagged_at),
                               updated_at = now()
                          FROM hit
                         WHERE mp.repo_id = %s AND mp.odoo_version = %s
                           AND mp.name = hit.name AND mp.state = 'present'
                           AND (hit.flagged_at > %s OR NOT (hit.name = ANY(%s)))
                        RETURNING mp.name
                        """,
                        (odoo_version, repo_id, wanted, repo_id, odoo_version, read_at,
                         rewritten),
                    )
                    return sorted(r[0] for r in cur.fetchall())

    def consume_needs_rewrite(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> list[str]:
        """Atomically read AND clear the ``needs_rewrite`` names of *repo_id*.

        A crash between this call and the rewrite loses the flags; callers that
        need crash safety use :meth:`needs_rewrite_names` then
        :meth:`clear_needs_rewrite` after the write succeeded.
        """
        with self._conn(conn) as c:
            with self._write(c, self._repo_versions(c, repo_id)):
                rows = self._fetch_all(
                    c,
                    "UPDATE module_presence SET needs_rewrite = FALSE, updated_at = now() "
                    "WHERE repo_id = %s AND needs_rewrite RETURNING name",
                    (repo_id,),
                )
        return sorted(r["name"] for r in rows)

    # ------------------------------------------------------------------
    # repos lifecycle columns (H1, H4)
    # ------------------------------------------------------------------

    def _update_repo(self, conn: PgConn | None, repo_id: int, sql: str, params: tuple) -> None:
        with self._conn(conn) as c, self._tx(c):
            with c.cursor() as cur:
                cur.execute(sql, params)
                if cur.rowcount == 0:
                    raise RepoNotFoundError(f"repo id={repo_id} not found")

    def mark_presence_synced(
        self, repo_id: int, head_sha: str, *, conn: PgConn | None = None,
    ) -> None:
        """Advance ``repos.presence_head_sha``: the ledger fully reflects *head_sha*.

        Callers advance it only when no gate tripped and nothing is pending (H1).
        """
        if not head_sha:
            raise ValueError("head_sha is required")
        self._update_repo(
            conn, repo_id,
            "UPDATE repos SET presence_head_sha = %s WHERE id = %s",
            (head_sha, repo_id),
        )

    def set_lifecycle_attention(
        self, repo_id: int, text: str, *, conn: PgConn | None = None,
    ) -> None:
        """Persist a lifecycle problem on the repo (gate trip, undecidable name).

        Separate from ``repos.status``, which ``update_repo_status`` overwrites.
        """
        if not text:
            raise ValueError("attention text is required")
        self._update_repo(
            conn, repo_id,
            "UPDATE repos SET lifecycle_attention = %s, lifecycle_attention_at = now() "
            "WHERE id = %s",
            (text, repo_id),
        )

    def clear_lifecycle_attention(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> None:
        self._update_repo(
            conn, repo_id,
            "UPDATE repos SET lifecycle_attention = NULL, lifecycle_attention_at = NULL "
            "WHERE id = %s",
            (repo_id,),
        )

    # ------------------------------------------------------------------
    # Profile rename (L7)
    # ------------------------------------------------------------------

    def rename_profile(
        self, old_name: str, new_name: str, *, conn: PgConn | None = None,
    ) -> int:
        """Rewrite the denormalized ``profile_name`` of every ledger row (history included).

        Pass the connection of the profile-rename transaction (autocommit off)
        so both commit or neither does. Returns the number of rows rewritten.
        """
        if not old_name or not new_name:
            raise ValueError("old_name and new_name are required")
        if old_name == new_name:
            return 0
        with self._conn(conn) as c:
            versions = [
                r["odoo_version"] for r in self._fetch_all(
                    c,
                    "SELECT DISTINCT odoo_version FROM module_presence WHERE profile_name = %s",
                    (old_name,),
                )
            ]
            with self._write(c, versions):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET profile_name = %s, updated_at = now() "
                        "WHERE profile_name = %s",
                        (new_name, old_name),
                    )
                    return cur.rowcount

    # ------------------------------------------------------------------
    # Read side
    # ------------------------------------------------------------------

    def lifecycle_rows(
        self,
        name: str,
        odoo_version: str | None,
        allowed_profiles: list[str] | None,
        *,
        conn: PgConn | None = None,
    ) -> list[dict]:
        """Ledger rows about *name* visible to the caller's tenant scope.

        Returns the rows OF the name (``relation='self'``) and the rows of
        modules that recorded the name as a successor (``relation='predecessor'``,
        i.e. "renamed from" data), at *odoo_version* or at every version when
        it is None. ``allowed_profiles`` None means unscoped (admin); a list is
        enforced both by an explicit ``profile_name`` filter (fail-closed even
        for the table owner, which bypasses RLS) and by ``app.allowed_profiles``
        for the RLS policy; an empty list returns nothing. Ordered by version
        (numeric, newest first), relation, repo, name.
        """
        if allowed_profiles is not None and not allowed_profiles:
            return []
        guc = "*" if allowed_profiles is None else ",".join(allowed_profiles)
        params = {
            "name": name,
            "v": odoo_version,
            "scoped": allowed_profiles is not None,
            "allowed": list(allowed_profiles or []),
        }
        with self._conn(conn) as c, self._tx(c):
            with c.cursor() as cur:
                cur.execute("SET LOCAL app.allowed_profiles = %s", (guc,))
            return self._fetch_all(c, _LIFECYCLE_ROWS_SQL, params)

    def rows_for_repo(
        self, repo_id: int, *, conn: PgConn | None = None,
    ) -> list[dict]:
        """Every ledger row of *repo_id* (audit / ops), ordered by name."""
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                "SELECT * FROM module_presence WHERE repo_id = %s ORDER BY name",
                (repo_id,),
            )

    def retired_without_successor(
        self,
        *,
        odoo_version: str | None = None,
        profile_name: str | None = None,
        limit: int = 500,
        after_id: int | None = None,
        conn: PgConn | None = None,
    ) -> list[dict]:
        """Retired rows with a recorded removing commit but no successor (backfill input).

        Only rows whose repo is still registered (``local_path`` is needed to
        read git). Ordered by row id: at most *limit* rows with an id above
        *after_id* (the cursor - a row git has no evidence for keeps no
        successor, so without a cursor every re-run would read the same first
        page). Keys: id, repo_id, name, odoo_version, profile_name, path,
        manifest_file, removing_commit_sha, local_path.
        """
        with self._conn(conn) as c:
            return self._fetch_all(
                c,
                "SELECT mp.id, mp.repo_id, mp.name, mp.odoo_version, mp.profile_name, "
                "mp.path, mp.manifest_file, mp.removing_commit_sha, r.local_path "
                "FROM module_presence mp JOIN repos r ON r.id = mp.repo_id "
                "WHERE mp.state = 'retired' AND mp.successor_names IS NULL "
                "AND mp.removing_commit_sha IS NOT NULL "
                "AND (%(v)s::text IS NULL OR mp.odoo_version = %(v)s) "
                "AND (%(p)s::text IS NULL OR mp.profile_name = %(p)s) "
                "AND (%(after)s::bigint IS NULL OR mp.id > %(after)s) "
                "ORDER BY mp.id "
                "LIMIT %(limit)s",
                {"v": odoo_version, "p": profile_name, "after": after_id,
                 "limit": max(0, int(limit))},
            )

    def shipped_names(
        self, odoo_version: str, *, conn: PgConn | None = None,
    ) -> set[str]:
        """Names some repo's ledger row has ``present`` or ``excluded`` at the version."""
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT DISTINCT name FROM module_presence "
                "WHERE odoo_version = %s AND state <> 'retired'",
                (odoo_version,),
            )
        return {r["name"] for r in rows}

    def record_successor(
        self, row_id: int, successor: Successor, *, conn: PgConn | None = None,
    ) -> bool:
        """Set the successor of a retired row that has none (successor backfill).

        Never overwrites a recorded successor and never touches a live row, so
        a re-run is a no-op. Returns True when the row was updated.
        """
        with self._conn(conn) as c:
            target = self._fetch_one(
                c, "SELECT odoo_version, name FROM module_presence WHERE id = %s",
                (row_id,),
            )
            if target is None:
                return False
            stored = self._storable_successor(c, target["name"], successor)
            if stored is None:
                return False
            with self._write(c, [target["odoo_version"]]):
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE module_presence SET successor_names = %s, "
                        "successor_source = %s, updated_at = now() "
                        "WHERE id = %s AND state = 'retired' AND successor_names IS NULL",
                        (list(stored.names), stored.source, row_id),
                    )
                    return cur.rowcount == 1

    def lifecycle_counts(
        self, repo_ids: Iterable[int], *, conn: PgConn | None = None,
    ) -> dict[int, dict[str, int]]:
        """Per-repo ``{present, excluded, retired, retire_pending, needs_rewrite}`` counts.

        Every requested repo id is in the result (zeros when it has no rows).
        """
        ids = sorted(set(repo_ids))
        out = {
            rid: {"present": 0, "excluded": 0, "retired": 0,
                  "retire_pending": 0, "needs_rewrite": 0}
            for rid in ids
        }
        if not ids:
            return out
        with self._conn(conn) as c:
            rows = self._fetch_all(
                c,
                "SELECT repo_id, "
                "count(*) FILTER (WHERE state = 'present') AS present, "
                "count(*) FILTER (WHERE state = 'excluded') AS excluded, "
                "count(*) FILTER (WHERE state = 'retired') AS retired, "
                "count(*) FILTER (WHERE retire_pending) AS retire_pending, "
                "count(*) FILTER (WHERE needs_rewrite) AS needs_rewrite "
                "FROM module_presence WHERE repo_id = ANY(%s) GROUP BY repo_id",
                (ids,),
            )
        for r in rows:
            out[r["repo_id"]] = {k: int(r[k]) for k in out[r["repo_id"]]}
        return out

    def recent_retirements(
        self, *, per_version: int, conn: PgConn | None = None,
    ) -> dict[str, dict]:
        """The latest retirements of each Odoo version (admin lifecycle page).

        Returns ``{odoo_version: {"total": n, "rows": [...]}}``: ``total`` is
        the number of retired rows at the version, ``rows`` at most
        *per_version* of them, newest first (``state_changed_at`` DESC, then
        ``id`` DESC). Rows of deleted repos (``repo_id`` NULL) are included:
        retired rows are history. Each row carries the repo identity,
        ``retire_reason``, ``state_changed_sha`` / ``state_changed_at``, the
        removing commit and the successor columns.

        Unscoped (every profile), so only a global admin may see the result.
        ``app.allowed_profiles`` is ``'*'`` for the read, so the answer does
        not depend on whether the session's role bypasses row-level security.
        """
        limit = max(int(per_version), 0)
        with self._conn(conn) as c, self._tx(c):
            with c.cursor() as cur:
                cur.execute("SET LOCAL app.allowed_profiles = '*'")
            rows = self._fetch_all(
                c,
                """
                SELECT * FROM (
                    SELECT mp.id, mp.repo_id, mp.repo_basename, mp.repo_url,
                           mp.repo_branch, mp.profile_name, mp.odoo_version, mp.name,
                           mp.path, mp.retire_reason, mp.state_changed_sha,
                           mp.state_changed_at, mp.removing_commit_sha,
                           mp.removing_commit_date, mp.removing_commit_subject,
                           mp.successor_names, mp.successor_source,
                           count(*) OVER (PARTITION BY mp.odoo_version) AS version_total,
                           row_number() OVER (
                               PARTITION BY mp.odoo_version
                               ORDER BY mp.state_changed_at DESC NULLS LAST, mp.id DESC
                           ) AS rn
                    FROM module_presence mp
                    WHERE mp.state = 'retired'
                ) ranked
                WHERE rn <= greatest(%s, 1)
                ORDER BY odoo_version, rn
                """,
                (limit,),
            )
        out: dict[str, dict] = {}
        for r in rows:
            rank = r.pop("rn")
            block = out.setdefault(
                r["odoo_version"], {"total": int(r["version_total"]), "rows": []},
            )
            r.pop("version_total")
            if rank <= limit:
                block["rows"].append(r)
        return out
