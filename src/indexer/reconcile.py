# SPDX-License-Identifier: AGPL-3.0-or-later
# src/indexer/reconcile.py
"""Per-version module lifecycle reconcile (ADR-0056) - the ONLY place a module
is retired from the index.

The per-repo index path (``pipeline_repo._index_repo``) only OBSERVES: it
commits the ``present`` / ``excluded`` ledger rows of its scan and flags the
names its scan no longer contains ``retire_pending``. :func:`reconcile_version`
runs once per Odoo version after the repos of a run were indexed (end of
``index_profile``; after every profile worker joined in ``index_all``), holds
the ledger lock ``retire:<version>`` for its whole duration, re-reads ledger
ownership under it and decides every pending name on its own (review H5):

1. **Another repo still ships the name** (a ``present`` row outside the
   retiring repos) and no unsynced repo may also ship it (case 2's rule) ->
   the node survives: ``drop_module_owner`` resets its
   ownership (Module and whole subtree) to exactly the surviving owners, the
   retiring profiles' embeddings are deleted, the survivors are marked
   ``needs_rewrite`` so their next run rewrites the node's identity (M5).
2. **A repo that may still ship it is not synced** (with or without another
   present owner; its
   ledger does not reflect its HEAD: it had the name at its last observation,
   or it was never observed and its checkout tracks a manifest of the name or
   cannot be read by git - :class:`PotentialOwners`, decided per name) ->
   undecidable this run: nothing is deleted, the row stays pending, the
   retiring repo gets ``lifecycle_attention`` and the run exits non-zero
   (never a silent freeze).
3. **Nobody ships it** -> dependents are collected first (their ``DEPENDS_ON``
   edges vanish with the node), then ``retire_modules`` (Module + subtree),
   the embeddings of every owning profile are deleted, and only then the
   ledger row becomes ``retired`` with the removing commit and successor the
   index path recorded (review C1). A name a concurrent run re-wrote after this
   run started (``skipped_recent``) stays pending.

Entity prunes deferred for unsynced siblings (``shared_unsynced``) whose
siblings synced without present-owning the module send the owner back to
prune (``needs_rewrite``, :meth:`_Reconciler.resolve_prune_deferrals`).

Then the orphan sweep (review M6, H5b) removes what the ledger never saw
(nodes indexed before the ledger existed, debris of the old Module-only
``--gc``): Module nodes with no ``present`` row anywhere, attributed through
their own ``profile[]`` / ``repo_id`` and swept only when every repo of those
profiles at the version is synced; module-owned children whose Module is gone;
embedding groups no live owner accounts for. Each is removed only when git
proves it gone - no checkout of an owning profile ships a manifest of it in
its raw HEAD tree (ADR-0057 phase 2, no ratio, no approval); the embedding
sweep also needs a graph that has a Module node for every present module.
What git cannot prove gone is kept and reported. The shared-module prune
judges each candidate by every owner's HEAD source (the same oracle as the
per-repo entity prune). Finally the version-wide GCs run (``gc_orphan_asset_bundles``,
``relink_unresolved_placeholders`` then ``gc_unresolved_placeholders`` - the
relink moves placeholder edges onto targets indexed since, the GC is skipped
when it fails - and ``gc_null_repo_dep_stubs`` once every
profile of the version ran) and, whenever anything was deleted or re-owned
(with or without the sweep), the same-name INHERITS re-link
(``reconcile_same_name_inherits``: DETACH DELETE drops the extender-to-definer
edges of a retired definer, review L3).

``retire=False`` (CLI ``--no-retire``) and ``dry_run=True`` delete nothing and
write nothing; the report still lists what would happen.

:func:`reconcile_removed_repos` is the Web UI repo/profile delete variant: the
same per-name decision for the removed repos' names, plus their Module nodes
the ledger never recorded, without the version-wide sweep.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from pathlib import Path

from src.clone_ops import has_checkout
from src.db.module_presence import (
    ModulePresenceStore,
    RetireEvidence,
)
from src.db.module_presence import (
    Successor as LedgerSuccessor,
)
from src.indexer.cross_repo import find_dependent_repos
from src.indexer.lifecycle import (
    BLOCKED_ERROR_PREFIX,
    BLOCKED_SKIPPED_RECENT,
    BLOCKED_UNDECIDABLE_PREFIX,
    SUCCESSOR_OLD_TECHNICAL_NAME,
    reconcile_may_retry,
    removal_evidence,
)
from src.indexer.models import EXCLUSION_UNPARSEABLE, ModuleOwner
from src.indexer.protocols import IndexWriterProtocol

_logger = logging.getLogger(__name__)

_MANIFEST_CANDIDATES = ("__manifest__.py", "__openerp__.py")
_RETRY_ATTEMPTS = 3
_RETRY_BASE_DELAY_S = 0.5


@dataclass
class ReconcileReport:
    """What one :func:`reconcile_version` call decided and did.

    Name lists are sorted. In a dry run the action lists (``retired``,
    ``owner_dropped``, ``orphans_swept``, ...) are what WOULD happen. With
    ``retire_enabled`` False every eligible pending name is in ``blocked`` as
    ``no_retire`` and no sweep runs (nor with ``sweep=False``). ``undecidable``
    maps a pending name to the repos that must sync before it can be decided;
    ``blocked`` maps a pending name to the reason it was not evaluated (a repo
    gate trip, ``no_retire``);
    ``orphans_deferred`` maps an orphan Module to the unsynced profiles that
    still claim it; ``child_orphans_deferred`` lists the module-less names
    whose children the sweep keeps because some repo at the version is not
    synced (children carry no profile, so any unsynced repo holds them).
    ``modules_deleted`` / ``children_deleted`` count the Neo4j nodes the
    cascade removed (0 in a dry run). ``gates_tripped`` holds
    ``embedding_sweep:graph_unhealthy`` when a graph that lost Module nodes of
    present modules held the orphan embedding groups
    (``embedding_orphans_held``; ``embedding_orphans`` lists only groups that
    were, or in a dry run would be, deleted). Git evidence, no ratio
    (ADR-0057 phase 2): ``orphans_kept`` / ``child_orphans_kept`` map an
    orphan (a module-less name) to the checkout that still ships it or cannot
    be read; ``embedding_orphans_kept`` lists the orphan groups a checkout of
    their profile still ships; ``shared_pruned`` entries carry the source
    oracle's ``kept`` / ``rels_kept`` (``outcome`` ``partial`` when some are
    kept). None of those is an exit 3.
    ``needs_attention`` is what makes the CLI exit 3.

    Also filled, executed or dry, for the operator and ``lifecycle-audit``:
    ``owners_kept`` maps an owner-dropped name to the repos that keep it;
    ``orphan_candidates`` / ``child_orphan_candidates`` are the orphans the
    sweep (when it runs) found decidable and git proves gone (swept);
    ``orphan_evidence`` (dry run only) maps an orphan Module to the git proof of
    how it left its repo: ``{repo_id, removing_commit: {sha, date, subject},
    successor: {names, source} | None}``.
    """
    odoo_version: str
    dry_run: bool = False
    retire_enabled: bool = True
    retired: list[str] = field(default_factory=list)
    owner_dropped: list[str] = field(default_factory=list)
    undecidable: dict[str, list[str]] = field(default_factory=dict)
    blocked: dict[str, str] = field(default_factory=dict)
    skipped_recent: list[str] = field(default_factory=list)
    orphans_swept: list[str] = field(default_factory=list)
    orphans_deferred: dict[str, list[str]] = field(default_factory=dict)
    child_orphans_swept: list[str] = field(default_factory=list)
    child_orphans_deferred: list[str] = field(default_factory=list)
    embedding_orphans: list[tuple[str, str, int]] = field(default_factory=list)
    embedding_orphans_held: list[tuple[str, str, int]] = field(default_factory=list)
    embedding_orphans_kept: list[tuple[str, str, int]] = field(default_factory=list)
    # The profile whose run reconciles this version once the graph is complete
    # again: a held profile with a repo here, else any profile with one (a run
    # reconciles only the versions of its own repos). None when no repo is
    # registered at it.
    embedding_sweep_run_profile: str | None = None
    orphans_kept: dict[str, str] = field(default_factory=dict)
    child_orphans_kept: dict[str, str] = field(default_factory=dict)
    embeddings_deleted: int = 0
    modules_deleted: int = 0
    children_deleted: int = 0
    dependents_reset: int = 0
    ledger_orphan_rows: int = 0
    gates_tripped: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    gc: dict[str, int] = field(default_factory=dict)
    presence_advanced: list[int] = field(default_factory=list)
    owners_kept: dict[str, list[str]] = field(default_factory=dict)
    orphan_candidates: list[str] = field(default_factory=list)
    child_orphan_candidates: list[str] = field(default_factory=list)
    orphan_evidence: dict[str, dict] = field(default_factory=dict)
    # Modules whose owner re-parses them next run to prune: the siblings its
    # shared_unsynced prune waited for synced without present-owning them.
    prune_rewrites: list[str] = field(default_factory=list)
    # Shared-module prune (B14, a module two or more repos ship): name ->
    # {stale, total, rels_stale, rels_total, cutoff, owners, verdicts, kept,
    # rels_kept, outcome} of what was (dry run: would be) removed, plus
    # {deleted, rels_deleted, embeddings_deleted} when executed; waiting for
    # unsynced repos that may ship it (name -> repo labels).
    # ``shared_prune_held`` stays empty since the source oracle decides
    # (ADR-0057 phase 2); kept for the report's shape.
    shared_pruned: dict[str, dict] = field(default_factory=dict)
    shared_prune_held: dict[str, dict] = field(default_factory=dict)
    shared_prune_waiting: dict[str, list[str]] = field(default_factory=dict)
    # Shared modules whose other owners re-parse them next run (needs_rewrite):
    # name -> the owners (repo labels) whose latest parse predates a child no
    # owner's latest parse accounts for.
    shared_prune_rewrites: dict[str, list[str]] = field(default_factory=dict)
    # Co-owned modules an owner EXCLUDED (installable False, license policy,
    # unparseable) while another repo still ships them: name -> the excluded
    # repos (labels) removed from the node (dry run: that would be).
    excluded_owner_dropped: dict[str, list[str]] = field(default_factory=dict)
    # Excluded co-owner drops waiting for unsynced repos that may ship the
    # module: name -> repo labels (re-evaluated every run; the node is untouched).
    excluded_owner_waiting: dict[str, list[str]] = field(default_factory=dict)
    # Orphan Module nodes kept because a repo still ships the name with a
    # manifest that was read but does not parse (ledger excluded/unparseable):
    # never swept until the manifest parses again.
    orphans_unparseable: list[str] = field(default_factory=list)

    @property
    def needs_attention(self) -> bool:
        return bool(self.gates_tripped or self.undecidable or self.errors)

    @property
    def deleted_anything(self) -> bool:
        return bool(
            self.retired or self.owner_dropped or self.orphans_swept
            or self.child_orphans_swept or self.embedding_orphans
            or (self.shared_pruned and not self.dry_run)
            or (self.excluded_owner_dropped and not self.dry_run)
        )

    def as_dict(self) -> dict:
        out = asdict(self)
        out["needs_attention"] = self.needs_attention
        return out


def _is_transient(exc: BaseException) -> bool:
    try:
        from neo4j.exceptions import ServiceUnavailable, SessionExpired, TransientError
        if isinstance(exc, TransientError | ServiceUnavailable | SessionExpired):
            return True
    except ImportError:  # pragma: no cover - neo4j is a hard dependency
        pass
    try:
        import psycopg2
        from psycopg2 import errors as pg_errors
        if isinstance(
            exc,
            pg_errors.DeadlockDetected | pg_errors.SerializationFailure
            | psycopg2.OperationalError,
        ):
            return True
    except ImportError:  # pragma: no cover - psycopg2 is a hard dependency
        pass
    text = f"{getattr(exc, 'code', '')} {exc}"
    return "DeadlockDetected" in text


def _retrying[T](label: str, fn: Callable[[], T]) -> T:
    """Run *fn*, retrying transient Neo4j / Postgres errors with backoff."""
    delay = _RETRY_BASE_DELAY_S
    for attempt in range(1, _RETRY_ATTEMPTS + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - re-raised unless transient
            if attempt == _RETRY_ATTEMPTS or not _is_transient(exc):
                raise
            _logger.warning(
                "reconcile %s: transient error (%s: %s), retry %d/%d in %.1fs",
                label, type(exc).__name__, exc, attempt, _RETRY_ATTEMPTS - 1, delay,
            )
            time.sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")  # pragma: no cover


POTENTIAL_OWNER_HAD_NAME = "had_name"
POTENTIAL_OWNER_SHIPS_NAME = "ships_name"
POTENTIAL_OWNER_UNREADABLE = "checkout_unreadable"
_NEVER_SYNCED = "never_synced"


class PotentialOwners:
    """Per-module answer to "could an unsynced repo still ship this name" (H5a, F48).

    The one rule the reconcile (pending names), the entity prune
    (``pipeline_repo._prune_reparsed_modules``) and, through them, the
    dry-run ``lifecycle-audit`` apply. A repo whose ledger does not reflect
    its HEAD (``ModulePresenceStore.potential_owners_unsynced``) blocks the
    name only when it may actually ship it:

    - it has a ledger observation: its last one had the name
      ``present``/``excluded`` (``why='had_name'``);
    - it was never observed and has a checkout: git tracks a manifest of the
      name in it, through the same version dispatch as the scan
      (``why='ships_name'``), or git tracking of the checkout is unavailable
      (not a git work tree, no commit, git refusing it), so the answer is
      unknown and the repo counts as an owner (``why='checkout_unreadable'``);
    - it was never observed and has no checkout (``clone_ops.checkout_state``): it cannot ship
      anything until it is cloned, and then its modules are simply added, so
      it never blocks (a never-cloned registration must not hold a version's
      retirements hostage, lane-db concern 1).

    A never-observed repo whose version rule places its modules at another
    version ships nothing at this one. The tracked names of each checkout are
    read once per instance (one decision pass).
    """

    def __init__(self, store, *, conn=None) -> None:
        self._store = store
        self._conn = conn
        self._tracked: dict[int, set[str] | None] = {}

    def blockers(
        self,
        name: str,
        odoo_version: str,
        exclude_repo_ids: Iterable[int | None] = (),
    ) -> list[dict]:
        """The unsynced repos that may ship *name* at the version.

        Rows of ``potential_owners_unsynced`` (repo_id, repo_url,
        repo_basename, profile_name, head_sha, presence_head_sha, url, local_path,
        clone_status, last_indexed_at, repo_branch, profile_version) with ``why`` one of
        ``POTENTIAL_OWNER_HAD_NAME``, ``POTENTIAL_OWNER_SHIPS_NAME``,
        ``POTENTIAL_OWNER_UNREADABLE``; repos in *exclude_repo_ids* are left out.
        """
        excluded = {r for r in exclude_repo_ids if r is not None}
        kwargs = {"conn": self._conn} if self._conn is not None else {}
        out: list[dict] = []
        for row in self._store.potential_owners_unsynced(name, odoo_version, **kwargs):
            if row["repo_id"] in excluded:
                continue
            if row["why"] != _NEVER_SYNCED:
                out.append(row)
                continue
            why = self._checkout_verdict(row, name, odoo_version)
            if why is not None:
                out.append({**row, "why": why})
        return out

    def _checkout_verdict(self, row: Mapping, name: str, odoo_version: str) -> str | None:
        if not has_checkout(row):
            return None
        repo_id = row["repo_id"]
        if repo_id not in self._tracked:
            self._tracked[repo_id] = _tracked_module_names(row, odoo_version)
        names = self._tracked[repo_id]
        if names is None:
            return POTENTIAL_OWNER_UNREADABLE
        return POTENTIAL_OWNER_SHIPS_NAME if name in names else None


def _tracked_module_names(row: Mapping, odoo_version: str) -> set[str] | None:
    """Names of the modules git tracks in the repo's checkout at *odoo_version*.

    None when git tracking is unavailable. The manifests go through the scan's
    version dispatch (``registry.filter_manifest_paths``) for the version the
    repo's version rule gives (``registry.resolve_repo_version``); a repo
    placed at another version ships nothing here.
    """
    from src.git_utils import list_tracked_manifests
    from src.indexer.registry import filter_manifest_paths, resolve_repo_version

    local_path = str(row["local_path"])
    tracked = list_tracked_manifests(local_path)
    if tracked is None:
        return None
    repo_version = resolve_repo_version(
        local_path, branch=row.get("repo_branch"),
        profile_version=row.get("profile_version") or odoo_version,
    ).odoo_version
    if repo_version is not None and repo_version != odoo_version:
        return set()
    root_name = Path(local_path.rstrip("/")).name
    return {
        (Path(p).parent.name or root_name)
        for p in filter_manifest_paths(tracked, repo_version or odoo_version)
    }


def _head_shipped_names(row: Mapping, odoo_version: str) -> set[str] | None:
    """Module names the checkout of *row* ships at *odoo_version* by its raw
    HEAD tree (``git_utils.head_tree_module_names``: any manifest, no version
    dispatch - the evidence must not depend on what the scan accepts).

    The repo's version rule (``registry.resolve_repo_version``) still applies:
    a repo placed at another version ships nothing here (a re-keyed module's
    old node is provably not shipped at this version). None when the
    checkout is missing or git cannot list it (nothing can be proven).
    """
    from src.git_utils import head_tree_module_names
    from src.indexer.registry import resolve_repo_version

    local_path = row.get("local_path")
    if not has_checkout(row):
        return None
    repo_version = resolve_repo_version(
        str(local_path), branch=row.get("repo_branch"),
        profile_version=row.get("profile_version") or odoo_version,
    ).odoo_version
    if repo_version is not None and repo_version != odoo_version:
        return set()
    return head_tree_module_names(local_path)


def _owner_file_prefixes(owners: Iterable[Mapping]) -> list[str]:
    """Directory prefixes (``/``-terminated) of every owner's copy of a module.

    Repo-relative ``path`` and the absolute path under the repo checkout, the
    two forms a LintViolation ``file_path`` may be stored in.
    """
    candidates: set[str] = set()
    for o in owners:
        rel = (o.get("path") or "").strip("/")
        if not rel:
            continue
        candidates.add(rel)
        if o.get("local_path"):
            candidates.add(str(Path(o["local_path"]) / rel))
    return sorted(c.rstrip("/") + "/" for c in candidates)


def _owner_anchors(owners: Iterable[Mapping]) -> list[str]:
    """Every form (``/``-terminated) a file path of a shared module's copy may
    start with: each owner's repo-relative module directory and its absolute
    path under the owner's checkout (longest first, so a nested directory
    wins). A repo-root module (empty ``path``) contributes its absolute form
    only - an empty relative prefix would match every path."""
    out: set[str] = set()
    for o in owners:
        rel = (o.get("path") or "").strip("/")
        if rel:
            out.add(rel + "/")
        if o.get("local_path"):
            out.add(str(Path(o["local_path"]) / rel).rstrip("/") + "/")
    return sorted(out, key=len, reverse=True)


def _reanchor(path: str | None, owner: Mapping, anchors: list[str]) -> str | None:
    """*path* (a file of some owner's copy) moved into *owner*'s module
    directory, repo-relative; unchanged when it starts with no owner's
    directory (the oracle then cannot map it and keeps the item)."""
    if not path:
        return path
    p = path.replace("\\", "/")
    for prefix in anchors:
        if p.startswith(prefix):
            inner = p[len(prefix):]
            rel = (owner.get("path") or "").strip("/")
            return f"{rel}/{inner}" if rel else inner
    return path


def _owner_record_state(owners: Iterable[Mapping]) -> str:
    """Fingerprint of the owners' complete-parse records (repo, time, token)."""
    return ";".join(sorted(
        f"{o['repo_id']}@{o['last_full_parse_at'].isoformat()}#{o.get('last_full_parse_run') or ''}"
        for o in owners
    ))


def _owner_checkout_untrusted(owner: dict, cache: dict[str, str | None]) -> bool:
    """True when the owner's checkout HEAD is not ``presence_head_sha``, the
    commit its ledger last reflected (only a run whose scan passed G-A
    advances it). The shared prune reads each owner's HEAD tree; a checkout
    another run left on the wrong branch, or a repo never synced, proves
    nothing. One ``git rev-parse`` per checkout per reconcile (*cache*)."""
    local = owner.get("local_path")
    if not local:
        return False  # judged unavailable anyway ("owner checkout path unknown")
    if local not in cache:
        from src.indexer import incremental

        cache[local] = (
            incremental.get_repo_head(Path(local)) if Path(local).is_dir() else None
        )
    head = cache[local]
    return head is None or head != owner.get("presence_head_sha")


def _owner_embedding_marks(owners: Iterable[Mapping]) -> list[tuple[str, object]] | None:
    """``(profile, embedded_since)`` per owner, or None when some owner's latest
    complete parse did not (fully) embed its copy - its rows cannot tell what
    that parse produced, so the shared prune leaves the embeddings alone."""
    marks = [(o.get("profile_name"), o.get("last_full_parse_embedded_at")) for o in owners]
    if any(since is None or not profile for profile, since in marks):
        return None
    return marks


def _repo_label(row: Mapping) -> str:
    return f"{row.get('repo_basename') or '?'} (repo id={row.get('repo_id')})"


def embedding_sweep_hint(version: str, run_profile: str | None) -> str:
    """How to release an embedding sweep of *version* held by a graph that lost
    Module nodes of present modules (``embedding_sweep:graph_unhealthy``)."""
    if run_profile is None:
        return f" (no repo is registered at {version}: no index run reconciles it)"
    return (
        f"; re-write the missing modules (`index-repo --profile {run_profile} --full` "
        "for the profile that ships them) and the next run judges the orphans by git"
    )


class _Reconciler:
    def __init__(
        self,
        odoo_version: str,
        *,
        writer: IndexWriterProtocol,
        store: ModulePresenceStore,
        conn,
        run_started_at,
        retire: bool,
        allow_mass_retire: bool,
        dry_run: bool,
        report: ReconcileReport,
        assume_written: Iterable[str] = (),
    ) -> None:
        self.v = odoo_version
        self.writer = writer
        self.store = store
        self.conn = conn
        self.run_started_at = run_started_at
        self.execute = retire and not dry_run
        self.allow_mass_retire = allow_mass_retire
        self.report = report
        self._attention: dict[int, list[str]] = {}
        self._owners = PotentialOwners(store, conn=conn)
        # Dry run: repos whose presence head WOULD advance (step 1b), treated
        # as synced by the sweep exactly like the executed mark_presence_synced.
        self._assumed_synced: set[int] = set()
        self._heads: dict[int, str | None] | None = None
        self.observed_heads: dict[int, str] = {}
        # Raw HEAD-tree module names per checkout (orphan / embedding evidence).
        self._shipped: dict[int | None, set[str] | None] = {}
        self.assume_written = set(assume_written)

    # --- helpers -------------------------------------------------------------

    def _attend(self, repo_id: int | None, text: str) -> None:
        if repo_id is None:
            return
        bucket = self._attention.setdefault(repo_id, [])
        if text not in bucket:
            bucket.append(text)

    def flush_attention(self) -> None:
        """Append this reconcile's messages to each repo's lifecycle_attention.

        The index path already replaced the column with its own scan signals
        in this run, so appending keeps both.
        """
        if self.report.dry_run:
            return
        from src.db.pg import repo_store
        for repo_id, messages in sorted(self._attention.items()):
            try:
                current = (repo_store().get_repo_by_id(repo_id) or {}).get(
                    "lifecycle_attention",
                ) or ""
                parts = [p for p in current.split("; ") if p]
                for m in messages:
                    if m not in parts:
                        parts.append(m)
                self.store.set_lifecycle_attention(
                    repo_id, "; ".join(parts), conn=self.conn,
                )
            except Exception:  # noqa: BLE001 - attention is best-effort, never fatal
                _logger.exception(
                    "reconcile %s: could not write lifecycle_attention for repo id=%s",
                    self.v, repo_id,
                )

    def _block(self, rows: Iterable[Mapping], reason: str) -> None:
        if not self.execute:
            return
        ids = [r["id"] for r in rows]
        if ids:
            self.store.mark_retire_blocked(ids, reason, conn=self.conn)

    def _repo_head(self, repo_id: int | None) -> str | None:
        """The registered repo's current HEAD (``repos.head_sha``), None when gone.

        A repo whose run kept ``head_sha`` back (an unrecorded cross-repo
        propagation, ADR-0007 W14 note 3) reports the HEAD that run observed
        instead (*observed_heads* of :func:`reconcile_version`): the commit at
        which a pending name was seen absent, not an older one that still
        shipped it."""
        if repo_id is None:
            return None
        if repo_id in self.observed_heads:
            return self.observed_heads[repo_id]
        if self._heads is None:
            self._heads = {
                r["repo_id"]: r.get("head_sha")
                for r in self.store.repo_sync_state(self.v, conn=self.conn)
            }
        return self._heads.get(repo_id)

    def _checkout_claim(self, rows: Iterable[Mapping], name: str) -> str | None:
        """Why *name* cannot be proven gone from the checkouts *rows* (repo sync
        rows): the first repo whose raw HEAD tree still ships a manifest of it,
        or whose checkout cannot be read (``_head_shipped_names`` None). None
        when every checkout proves it absent - or when there is no checkout
        (nothing registered can ship it). Each tree is read once per reconcile.
        """
        for row in rows:
            rid = row.get("repo_id")
            if rid not in self._shipped:
                self._shipped[rid] = _head_shipped_names(row, self.v)
            names = self._shipped[rid]
            if names is None:
                return f"{_repo_label(row)}: checkout missing or unreadable"
            if name in names:
                return f"{_repo_label(row)}: manifest in the HEAD tree"
        return None

    def _commit_retired(self, rows: Iterable[Mapping]) -> None:
        """Record each row ``retired`` at its repo's HEAD (``state_changed_sha``)."""
        for r in rows:
            self.store.commit_retired(
                r["repo_id"], r["name"],
                row_id=r["id"] if r["repo_id"] is None else None,
                head_sha=self._repo_head(r["repo_id"]),
                conn=self.conn,
            )

    def _delete_embeddings(
        self, name: str, profiles: Iterable[str], *, expected: int | None = None,
    ) -> int:
        from src.indexer.writer_pgvector import delete_module_embeddings
        n = _retrying(
            f"embeddings[{name}]",
            lambda: delete_module_embeddings(
                self.conn, name, self.v, sorted(set(profiles)), expected=expected,
            ),
        )
        self.report.embeddings_deleted += n
        return n

    def _count_deleted(self, result: Mapping) -> None:
        self.report.modules_deleted += int(result.get("modules") or 0)
        self.report.children_deleted += int(result.get("children") or 0)

    def _reset_dependents(self, names: set[str], exclude_basenames: set[str]) -> None:
        if not names:
            return
        basenames = [
            b for b in find_dependent_repos(self.writer.driver, self.v, names)
            if b not in exclude_basenames
        ]
        if not basenames or not self.execute:
            return
        from src.db.pg import repo_store
        ids = repo_store().get_repo_ids_by_local_path_basenames(basenames, self.v)
        if ids:
            n = repo_store().reset_head_sha(ids)
            self.report.dependents_reset += n
            _logger.info(
                "reconcile %s: reset head_sha on %d repo(s) depending on retired "
                "module(s) %s", self.v, n, ", ".join(sorted(names)),
            )

    # --- 1. pending names ----------------------------------------------------

    def pending(self, only_names: set[str] | None = None) -> None:
        rows = self.store.pending_retirements(self.v, conn=self.conn)
        by_name: dict[str, list[dict]] = {}
        for r in rows:
            if only_names is not None and r["name"] not in only_names:
                continue
            by_name.setdefault(r["name"], []).append(r)

        to_retire: dict[str, list[dict]] = {}
        for name in sorted(by_name):
            name_rows = by_name[name]
            eligible = [r for r in name_rows if reconcile_may_retry(r["retire_blocked_by"])]
            held = sorted({
                r["retire_blocked_by"] for r in name_rows
                if not reconcile_may_retry(r["retire_blocked_by"])
            })
            if held:
                self.report.blocked[name] = ", ".join(held)
            if not eligible:
                continue
            if not self.report.retire_enabled:
                self.report.blocked.setdefault(name, "no_retire")
                continue
            retiring_ids = {r["repo_id"] for r in eligible if r["repo_id"] is not None}
            owners = [
                o for o in self.store.other_present_owners(name, self.v, conn=self.conn)
                if o["repo_id"] not in retiring_ids
            ]
            # One rule for both outcomes (F48): an unsynced repo that may ship
            # the name must be heard before its ownership is decided - a drop
            # would reset the node (and subtree) to the synced survivors only,
            # hiding it from the unsynced repo's profile until that repo re-ran.
            blockers = self._owners.blockers(
                name, self.v, retiring_ids | {o["repo_id"] for o in owners},
            )
            if owners and not blockers:
                self._drop_owner(name, eligible, owners)
                continue
            if blockers:
                labels = [f"{_repo_label(b)} [{b['why']}]" for b in blockers]
                self.report.undecidable[name] = labels
                text = (
                    f"{BLOCKED_UNDECIDABLE_PREFIX} {name}@{self.v} kept: repo(s) "
                    f"{', '.join(labels)} not synced"
                )
                _logger.warning("reconcile %s: %s", self.v, text)
                self._block(eligible, text)
                for r in eligible:
                    self._attend(r["repo_id"], text)
                continue
            to_retire[name] = eligible

        if to_retire:
            self._retire(to_retire)

    def _drop_owner(self, name: str, rows: list[dict], owners: list[dict]) -> None:
        survivor_profiles = {o["profile_name"] for o in owners}
        gone_profiles = {r["profile_name"] for r in rows} - survivor_profiles
        self.report.owners_kept[name] = sorted({_repo_label(o) for o in owners})
        if not self.execute:
            self.report.owner_dropped.append(name)
            return
        try:
            _retrying(
                f"drop_module_owner[{name}]",
                lambda: self.writer.drop_module_owner(self.v, name, [
                    ModuleOwner(
                        profile_name=o["profile_name"],
                        repo_basename=o["repo_basename"],
                        path=o["path"],
                        repo_id=o["repo_id"],
                        repo_url=o["repo_url"],
                    )
                    for o in owners
                ]),
            )
            if gone_profiles:
                self._delete_embeddings(name, gone_profiles)
            for repo_id in sorted({o["repo_id"] for o in owners}):
                self.store.mark_needs_rewrite(repo_id, name, conn=self.conn)
            self._commit_retired(rows)
        except Exception as exc:  # noqa: BLE001 - one name never aborts the others
            self._error(name, rows, exc)
            return
        self.report.owner_dropped.append(name)

    def drop_excluded_owners(self) -> None:
        """Remove a repo that EXCLUDED a module from the node another repo still ships.

        The same outcome as a co-owner's retirement (:meth:`_drop_owner`): the
        node's ownership becomes exactly the present owners, the excluded
        repo's tests and its profile's embeddings of the module go, and the
        survivors re-write the module (``needs_rewrite``). A module whose only
        repo excluded it is left to the orphan sweep, as before. While an
        unsynced repo may still ship the module (:class:`PotentialOwners`) the
        drop waits (``excluded_owner_waiting``) and is re-evaluated next run. Runs while the
        node still carries an excluded owner's profile (one no survivor has)
        or basename; once dropped it is a no-op, so the ledger row stays
        ``excluded`` untouched. With ``--no-retire`` it reports only. An
        ``unparseable`` exclusion never drops its repo (the manifest was read
        but does not parse; the repo may well still ship the module).
        """
        rows_read = getattr(self.store, "excluded_co_owner_rows", None)
        identity_read = getattr(self.writer, "module_identity", None)
        if not callable(rows_read) or not callable(identity_read):
            return
        by_name: dict[str, list[dict]] = {}
        for r in rows_read(self.v, conn=self.conn):
            # A manifest that does not parse says nothing about whether the
            # repo still ships the module: its ownership is kept as it is.
            if r.get("exclusion_reason") == EXCLUSION_UNPARSEABLE:
                continue
            by_name.setdefault(r["name"], []).append(r)
        if not by_name:
            return
        identity = identity_read(self.v, list(by_name)) or {}
        for name, rows in sorted(by_name.items()):
            node = identity.get(name)
            if node is None:
                continue
            excluded_ids = {r["repo_id"] for r in rows}
            owners = [
                o for o in self.store.other_present_owners(name, self.v, conn=self.conn)
                if o["repo_id"] not in excluded_ids
            ]
            if not owners:
                continue
            blockers = self._owners.blockers(
                name, self.v, excluded_ids | {o["repo_id"] for o in owners},
            )
            if blockers:
                self.report.excluded_owner_waiting[name] = sorted(
                    f"{_repo_label(b)} [{b['why']}]" for b in blockers
                )
                continue
            survivor_profiles = {o["profile_name"] for o in owners}
            gone_profiles = {r["profile_name"] for r in rows} - survivor_profiles
            gone_basenames = {r["repo_basename"] for r in rows} - {
                o["repo_basename"] for o in owners
            }
            if not (gone_profiles & set(node.get("profile") or [])
                    or gone_basenames & set(node.get("repos") or [])):
                continue
            self.report.excluded_owner_dropped[name] = sorted(_repo_label(r) for r in rows)
            self.report.owners_kept[name] = sorted({_repo_label(o) for o in owners})
            if not self.execute:
                continue
            try:
                _retrying(
                    f"drop_module_owner[excluded:{name}]",
                    lambda name=name, owners=owners: self.writer.drop_module_owner(
                        self.v, name, [
                            ModuleOwner(
                                profile_name=o["profile_name"],
                                repo_basename=o["repo_basename"],
                                path=o["path"],
                                repo_id=o["repo_id"],
                                repo_url=o["repo_url"],
                            )
                            for o in owners
                        ],
                    ),
                )
                if gone_profiles:
                    self._delete_embeddings(name, gone_profiles)
                for repo_id in sorted({o["repo_id"] for o in owners}):
                    self.store.mark_needs_rewrite(repo_id, name, conn=self.conn)
            except Exception as exc:  # noqa: BLE001 - one name never aborts the others
                message = f"{type(exc).__name__}: {exc}"[:300]
                self.report.errors[f"excluded_owner:{name}"] = message
                _logger.error(
                    "reconcile %s: dropping the excluding owner(s) of %s failed: %s",
                    self.v, name, message,
                )
                self.report.excluded_owner_dropped.pop(name, None)

    def _retire(self, to_retire: dict[str, list[dict]]) -> None:
        names = sorted(to_retire)
        if not self.execute:
            self.report.retired.extend(names)
            return
        retiring_basenames = {
            r["repo_basename"] for rows in to_retire.values() for r in rows
        }
        try:
            profiles_before = self.writer.module_profiles(self.v, names)
            self._reset_dependents(set(names), retiring_basenames)
            result = _retrying(
                "retire_modules",
                lambda: self.writer.retire_modules(
                    self.v, names, run_started_at=self.run_started_at,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            for name in names:
                self._error(name, to_retire[name], exc)
            return
        self._count_deleted(result)
        skipped = set(result.get("skipped_recent") or [])
        for name in names:
            rows = to_retire[name]
            if name in skipped:
                self.report.skipped_recent.append(name)
                self._block(rows, BLOCKED_SKIPPED_RECENT)
                continue
            try:
                profiles = set(profiles_before.get(name, [])) | {
                    r["profile_name"] for r in rows
                }
                self._delete_embeddings(name, profiles)
                self._commit_retired(rows)
            except Exception as exc:  # noqa: BLE001
                self._error(name, rows, exc)
                continue
            self.report.retired.append(name)

    def _error(self, name: str, rows: list[dict], exc: BaseException) -> None:
        message = f"{type(exc).__name__}: {exc}"[:300]
        self.report.errors[name] = message
        _logger.error("reconcile %s: %s not retired: %s", self.v, name, message)
        text = f"{BLOCKED_ERROR_PREFIX} {name}@{self.v} not retired ({message})"
        try:
            self._block(rows, text)
        except Exception:  # noqa: BLE001
            _logger.exception("reconcile %s: could not record the error on %s", self.v, name)
        for r in rows:
            self._attend(r["repo_id"], text)

    # --- 1b. presence heads held back only by pending names -------------------

    def advance_presence(self, advance: Mapping[int, str]) -> None:
        if not advance or not (self.execute or self.report.dry_run):
            return
        pending_rows = self.store.pending_retirements(self.v, conn=self.conn)
        if self.execute:
            still_pending = {r["repo_id"] for r in pending_rows}
        else:
            # What step 1 would have resolved (retired / owner dropped) is no
            # longer pending after an executed run.
            resolved = set(self.report.retired) | set(self.report.owner_dropped)
            still_pending = {r["repo_id"] for r in pending_rows if r["name"] not in resolved}
        for repo_id, head in sorted(advance.items()):
            if repo_id in still_pending or not head:
                continue
            if self.execute:
                self.store.mark_presence_synced(repo_id, head, conn=self.conn)
            else:
                self._assumed_synced.add(repo_id)
            self.report.presence_advanced.append(repo_id)

    # --- 1c. entity prunes deferred for unsynced siblings (F48) ---------------

    def resolve_prune_deferrals(self) -> None:
        """Send an owner back to prune a module its siblings turned out not to own.

        A ``shared_unsynced`` prune skip is recorded on the Module node with the
        never-synced repos it waited for (``prune_deferred_modules``). Once
        each of them is synced (or gone): when no repo other than the owner
        present-owns the module, the owner's row is flagged ``needs_rewrite``
        (its next run re-parses and prunes); when one does, the module is
        genuinely shared and the shared rule / M5 take over. Either way the
        record is cleared; a later deferral records a new one.
        """
        read = getattr(self.writer, "prune_deferred_modules", None)
        if not callable(read):
            return
        rows = read(self.v) or []
        if not rows:
            return
        sync = {r["repo_id"]: r for r in self.store.repo_sync_state(self.v, conn=self.conn)}

        def synced(repo_id) -> bool:
            row = sync.get(repo_id)
            return row is None or bool(row["synced"]) or repo_id in self._assumed_synced

        settled: list[str] = []
        for row in rows:
            name, owner_id = row["name"], row["repo_id"]
            if not all(synced(r) for r in row["waits_for"]):
                continue
            settled.append(name)
            others = self.store.other_present_owners(
                name, self.v, owner_id, conn=self.conn,
            )
            if others:
                continue
            self.report.prune_rewrites.append(name)
            if self.execute and owner_id is not None:
                self.store.mark_needs_rewrite(owner_id, name, conn=self.conn)
        if settled and self.execute:
            clear = getattr(self.writer, "clear_module_prune_deferred", None)
            if callable(clear):
                clear(self.v, settled)

    # --- 1d. modules several repos ship (B14 shared residue, F49) -----------

    def prune_shared(self) -> None:
        """Prune what no present owner of a shared module still defines.

        The per-repo entity prune never prunes a module another live repo also
        ships (``shared``): graph children carry no repo, so one copy's parse
        cannot tell the other copy's entities from stale ones. Here, per
        module M that two or more live repos have ``present`` at the version:

        * every owner row must record a complete parse of its copy
          (``last_full_parse_at``: not degraded, run token, trusted scan) and
          be neither ``needs_rewrite`` nor ``retire_pending`` - otherwise M
          waits for that owner's next complete parse;
        * cutoff = the OLDEST of those records. Each complete parse stamps
          every child and relationship it writes at or after its record, so
          one written before the cutoff (or never stamped) was produced by no
          owner's latest parse: that is what is removed (``written_before``
          mode of the writer prune: the same selection, the Module node,
          other modules, ``@framework`` / ``__unresolved__`` nodes and
          shared labels never touched; same-name INHERITS kept);
        * families an owner's parse did not observe are left out, the
          LintViolation selection covers every owner's module directory;
        * an unsynced repo that may ship M (:class:`PotentialOwners`) holds it
          (``shared_prune_waiting``; attention when it is not simply a
          checkout tracking M);
        * each candidate is judged by the SOURCE of every owner, never by a
          ratio (ADR-0057 phase 2, :meth:`_judge_shared`): it goes only when
          the source oracle (``prune_evidence``) calls it ``gone`` or
          ``superseded`` in EVERY owner's copy at its HEAD tree; what any
          owner's source still defines is kept with its embeddings and
          recorded on the Module node as a parser gap (``lifecycle-audit``
          ``parser_gaps``), never an exit 3. No approval;
          ``allow_mass_retire`` (emergency bypass) prunes the whole stale
          selection;
        * embeddings: a row of M in an owner profile goes when no owner's
          profile holds a row of its chunk key stamped since that owner's
          latest complete parse (``last_full_parse_embedded_at``) and it does
          not describe a kept entity - every chunk kind, before the graph
          prune, RLS-unrestricted, with the prior count as ``expected``. When
          some owner's latest parse did not embed completely the rows are left
          alone (``embeddings_stale`` None), as the per-repo prune does
          without embeddings.

        What remains undecided (stamped after the cutoff by no owner's latest
        parse) sends the owners whose latest parse predates it back to
        re-parse M (:meth:`_settle_shared`, ``shared_prune_rewrites``).
        The evaluated state (owner records + the indexer code digest,
        ``prune_evidence.prune_code_token``) is recorded on the Module node;
        M is examined again only once an owner's record or the code changed,
        so an unchanged night costs one ledger query and one batched read and
        a kept parser gap is never re-judged nightly. Runs in dry runs too
        (the audit's prediction), deleting and flagging nothing.
        """
        if not self.report.retire_enabled:
            return
        census = getattr(self.writer, "module_children_census", None)
        applied_read = getattr(self.writer, "shared_prune_states", None)
        shared_owners = getattr(self.store, "shared_module_owners", None)
        if not (callable(census) and callable(applied_read) and callable(shared_owners)):
            return
        from src.indexer.prune_evidence import prune_code_token

        token = prune_code_token()
        candidates: dict[str, list[dict]] = {}
        for name, owners in sorted(shared_owners(self.v, conn=self.conn).items()):
            if any(
                o["retire_pending"] or o["needs_rewrite"] or o["last_full_parse_at"] is None
                for o in owners
            ):
                continue
            candidates[name] = owners
        if not candidates:
            return
        applied = applied_read(self.v, list(candidates)) or {}
        heads: dict[str, str | None] = {}
        for name, owners in candidates.items():
            cutoff = min(o["last_full_parse_at"] for o in owners)
            for o in owners:
                o["_untrusted"] = _owner_checkout_untrusted(o, heads)
            # The trust of each owner's checkout is part of the evaluated
            # state: a kept set judged while an owner was untrusted is judged
            # again once its checkout is back on the trusted commit.
            untrusted = sorted(o["repo_id"] for o in owners if o["_untrusted"])
            state = f"{_owner_record_state(owners)}|untrusted={untrusted}|{token}"
            if applied.get(name) == state:
                continue
            owner_ids = [o["repo_id"] for o in owners]
            blockers = self._owners.blockers(name, self.v, owner_ids)
            if blockers:
                labels = [f"{_repo_label(b)} [{b['why']}]" for b in blockers]
                self.report.shared_prune_waiting[name] = labels
                if any(b["why"] != POTENTIAL_OWNER_SHIPS_NAME for b in blockers):
                    text = (
                        f"entity prune of shared module {name}@{self.v} deferred: "
                        f"repo(s) {', '.join(labels)} not synced may still ship it"
                    )
                    for rid in owner_ids:
                        self._attend(rid, text)
                continue
            skip = sorted({
                lb for o in owners for lb in (o.get("last_full_parse_unobserved") or [])
            })
            prefixes = _owner_file_prefixes(owners)
            counts = census(
                self.v, name, written_before=cutoff,
                file_prefixes=prefixes, skip_labels=skip,
            )
            if not counts["module_exists"]:
                continue
            embedded = _owner_embedding_marks(owners)
            summary = {
                "stale": counts["stale"], "total": counts["total"],
                "rels_stale": counts["rels_stale"], "rels_total": counts["rels_total"],
                "cutoff": cutoff.isoformat(),
                "owners": sorted(_repo_label(o) for o in owners),
            }
            judged = None
            if summary["stale"] or summary["rels_stale"]:
                judged = self._judge_shared(name, owners, cutoff, prefixes, skip)
                judged.update(total=counts["total"], rels_total=counts["rels_total"])
                summary.update(
                    verdicts=judged["verdicts"], kept=judged["kept"],
                    rels_kept=judged["rels_kept"],
                )
            keep_chunks = judged["chunk_filters"] if judged else []
            summary["embeddings_stale"] = (
                self._shared_stale_embeddings(name, embedded, delete=False, also_keep=keep_chunks)
                if embedded is not None else None
            )
            deletes = bool(judged and (judged["node_ids"] or judged["rel_ids"]))
            if not (deletes or summary["embeddings_stale"]):
                self._record_shared_gap(name, owners, judged)
                self._settle_shared(name, owners, cutoff, state, prefixes, skip)
                continue
            if not self.execute:
                self.report.shared_pruned[name] = summary
                self._settle_shared(name, owners, cutoff, state, prefixes, skip)
                continue
            try:
                self.report.shared_pruned[name] = {
                    **summary,
                    **self._prune_shared_module(
                        name, cutoff, prefixes, skip, embedded, summary["embeddings_stale"],
                        judged, keep_chunks,
                    ),
                }
                self._record_shared_gap(name, owners, judged)
                self._settle_shared(name, owners, cutoff, state, prefixes, skip)
            except Exception as exc:  # noqa: BLE001 - one name never aborts the others
                message = f"{type(exc).__name__}: {exc}"[:300]
                self.report.errors[f"shared_prune:{name}"] = message
                _logger.error(
                    "reconcile %s: shared-module prune of %s failed: %s", self.v, name, message,
                )

    def _judge_shared(
        self, name: str, owners: list[dict], cutoff, prefixes: list[str], skip: list[str],
    ) -> dict:
        """Source-oracle verdicts for a shared module's stale candidates.

        The candidates (``module_stale_children`` in cutoff mode) are judged
        against EACH owner's copy at its HEAD tree (``prune_evidence``); a file
        path is re-anchored into each owner's module directory first, since
        the copies may sit at different paths. A node or relationship is
        deleted only when every owner's oracle calls it ``gone`` or
        ``superseded``; ``allow_mass_retire`` deletes the whole stale
        selection. Returns ``{node_ids, rel_ids, kept, rels_kept, verdicts,
        sample, reason, fingerprint, paths, chunk_filters}`` (``node_ids`` /
        ``rel_ids`` None = the whole selection; ``chunk_filters``: the
        embedding rows of the kept entities, in every owner's path form).
        """
        from dataclasses import replace

        from src.indexer import prune_evidence as pe
        from src.indexer.models import to_repo_relative
        from src.indexer.writer_pgvector import kept_entity_chunk_filters

        rows = self.writer.module_stale_children(
            self.v, name, written_before=cutoff, file_prefixes=prefixes, skip_labels=skip,
        )
        nodes = [pe.stale_node_from_row(r) for r in rows.get("nodes") or []]
        rels = [pe.stale_rel_from_row(r) for r in rows.get("rels") or []]
        anchors = _owner_anchors(owners)
        node_ok: set[str] | None = None
        rel_ok: set[str] | None = None
        verdicts: dict[str, int] = {}
        reasons: list[str] = []
        anchored: list[tuple[dict, list]] = []
        first_source = None
        for o in owners:
            local = o.get("local_path")
            rel_dir = (o.get("path") or "").strip("/")
            if not local:
                source = pe.ModuleSource(
                    name, Path("."), (), False, "owner checkout path unknown",
                )
            elif o.get("_untrusted"):
                # Its checkout is not on the commit its ledger last reflected
                # (a G-A-failed run left it on another branch, or the repo was
                # never synced): that HEAD proves nothing about the trusted copy.
                source = pe.ModuleSource(
                    name, Path(local), (), False,
                    "owner checkout HEAD is not the commit its ledger last reflected",
                )
            else:
                source = pe.load_module_source(local, name, rel_dir)
            if first_source is None:
                first_source = source
            if source.reason:
                reasons.append(f"{_repo_label(o)}: {source.reason}")
            o_nodes = [
                replace(n, file_path=_reanchor(n.file_path, o, anchors)) for n in nodes
            ]
            o_rels = [
                replace(
                    r, start_file=_reanchor(r.start_file, o, anchors),
                    end_file=_reanchor(r.end_file, o, anchors),
                )
                for r in rels
            ]
            judged = pe.classify(source, o_nodes, o_rels)
            for k, v in judged.counts.items():
                verdicts[f"{_repo_label(o)}:{k}"] = v
            ids, rel_ids = set(judged.delete_node_ids), set(judged.delete_rel_ids)
            node_ok = ids if node_ok is None else node_ok & ids
            rel_ok = rel_ids if rel_ok is None else rel_ok & rel_ids
            anchored.append((o, o_nodes))
        node_ok = node_ok or set()
        rel_ok = rel_ok or set()
        if self.allow_mass_retire:
            node_ok = {n.id for n in nodes}
            rel_ok = {r.id for r in rels}
        kept_nodes = [n for n in nodes if n.id not in node_ok]
        kept_rels = [r for r in rels if r.id not in rel_ok]
        kept_ids = {n.id for n in kept_nodes}
        chunk_filters: list = []
        for o, o_nodes in anchored:
            local = o.get("local_path") or ""
            chunk_filters.extend(kept_entity_chunk_filters([
                replace(n, file_path=to_repo_relative(n.file_path, Path(local)) if local
                        and n.file_path else n.file_path)
                for n in o_nodes if n.id in kept_ids
            ]))
        sample = [n.describe() for n in kept_nodes] + [r.describe() for r in kept_rels]
        owner0 = owners[0]
        paths = [(owner0.get("path") or "").strip("/")]
        fingerprint = (
            f"{first_source.fingerprint if first_source else ''}|{pe.prune_code_token()}"
        )
        return {
            "node_ids": sorted(node_ok), "rel_ids": sorted(rel_ok),
            "kept": len(kept_nodes), "rels_kept": len(kept_rels),
            "verdicts": {k: v for k, v in sorted(verdicts.items()) if v},
            "sample": sample[:10], "reason": "; ".join(reasons) or None,
            "fingerprint": fingerprint, "paths": paths,
            "chunk_filters": sorted(set(chunk_filters), key=lambda f: tuple(x or "" for x in f)),
        }

    def _record_shared_gap(self, name: str, owners: list[dict], judged: dict | None) -> None:
        """Record (or clear) the parser gap the shared prune kept on the Module.

        Recorded under the first owner's repo id and module directory, so that
        owner's run re-parses the module once its tree or the indexer code
        changes (``pipeline_repo._parser_gap_state``), which re-evaluates the
        shared prune with a new owner record - never nightly. Dry runs write
        nothing.
        """
        if not self.execute:
            return
        kept = bool(judged and (judged["kept"] or judged["rels_kept"]))
        if not kept:
            clear = getattr(self.writer, "clear_module_parser_gap", None)
            if callable(clear):
                clear(self.v, [name])
            return
        record = getattr(self.writer, "record_module_parser_gap", None)
        if not callable(record):
            return
        record(
            self.v, name, repo_id=owners[0]["repo_id"], fingerprint=judged["fingerprint"],
            paths=judged["paths"], kept=judged["kept"], total=judged.get("total", 0),
            rels_kept=judged["rels_kept"], rels_total=judged.get("rels_total", 0),
            sample=judged["sample"], reason=judged["reason"],
        )
        _logger.warning(
            "reconcile %s: parser gap in shared module %s: kept %d node(s) and %d "
            "relationship(s) some owner's HEAD source still defines (re-evaluated when "
            "an owner's copy or the indexer code changes): %s",
            self.v, name, judged["kept"], judged["rels_kept"], "; ".join(judged["sample"]),
        )

    def _settle_shared(
        self, name: str, owners: list[dict], cutoff, state: str,
        prefixes: list[str], skip: list[str],
    ) -> None:
        """Send back the owners that can still decide what remains of M, then
        remember the evaluated owner-record state.

        A child (relationship) stamped at or after the cutoff whose run token
        is none of the owners' latest parses was written before those parses
        by an owner, or by a repo that is not an owner: only an owner whose
        latest complete parse STARTED before that stamp can still re-produce
        it or drop it. Those owners are flagged ``needs_rewrite`` - their next
        normal run re-parses just M - so the residue is decided without a
        source change. After their re-parse either the child carries a current
        owner token (it is live) or it predates every record (the next
        evaluation prunes it); flagging never repeats for the same child.
        """
        latest_read = getattr(self.writer, "module_unattributed_latest", None)
        if callable(latest_read):
            latest = latest_read(
                self.v, name,
                run_tokens=[o.get("last_full_parse_run") for o in owners],
                since=cutoff, file_prefixes=prefixes, skip_labels=skip,
            )
            if latest is not None:
                late = [o for o in owners if o["last_full_parse_at"] <= latest]
                if late:
                    self.report.shared_prune_rewrites[name] = sorted(
                        _repo_label(o) for o in late
                    )
                    if self.execute:
                        for o in late:
                            self.store.mark_needs_rewrite(o["repo_id"], name, conn=self.conn)
        if self.execute:
            self.writer.record_shared_prune(self.v, name, state)

    def _shared_stale_embeddings(
        self, name: str, embedded: list[tuple[str, object]], *, delete: bool,
        expected: int | None = None, also_keep=(),
    ) -> int:
        from src.indexer.writer_pgvector import shared_module_stale_embeddings

        with self._vec_conn() as conn:
            return _retrying(
                f"shared_prune_embeddings[{name}]",
                lambda: shared_module_stale_embeddings(
                    conn, name, self.v, embedded, delete=delete, expected=expected,
                    also_keep=also_keep,
                ),
            )

    def _prune_shared_module(
        self, name: str, cutoff, prefixes: list[str], skip: list[str],
        embedded: list[tuple[str, object]] | None, embeddings_expected: int | None,
        judged: dict | None, keep_chunks,
    ) -> dict:
        embeddings = 0
        if embedded is not None and embeddings_expected:
            embeddings = self._shared_stale_embeddings(
                name, embedded, delete=True, expected=embeddings_expected,
                also_keep=keep_chunks,
            )
        result: dict = {}
        if judged is not None and (judged["node_ids"] or judged["rel_ids"]):
            result = _retrying(
                f"shared_prune[{name}]",
                lambda: self.writer.prune_module_children(
                    self.v, name, written_before=cutoff,
                    file_prefixes=prefixes, skip_labels=skip,
                    only_ids=judged["node_ids"], only_rel_ids=judged["rel_ids"],
                ),
            )
        self.report.embeddings_deleted += embeddings
        self.report.children_deleted += int(result.get("deleted") or 0)
        _logger.info(
            "reconcile %s: shared module %s lost %d node(s), %d relationship(s) and %d "
            "embedding row(s) no present owner still defines",
            self.v, name, result.get("deleted") or 0, result.get("rels_deleted") or 0,
            embeddings,
        )
        return {
            "deleted": int(result.get("deleted") or 0),
            "rels_deleted": int(result.get("rels_deleted") or 0),
            "embeddings_deleted": embeddings,
        }

    # --- 2. orphan sweep -----------------------------------------------------

    def sweep(self) -> bool:
        """Orphan sweep; returns True when every repo at the version is synced.

        A name some repo still ships with a manifest that does not parse
        (ledger ``excluded``/``unparseable``) is never an orphan: its node and
        children are kept (``orphans_unparseable``) until the manifest parses.

        Unlike a pending name (which only a repo that had it, or a never
        observed checkout that tracks it, can still claim - :class:`PotentialOwners`),
        an orphan node carries no ledger
        history, so EVERY unsynced repo blocks the orphans of its profile - a
        registered repo whose checkout vanished may have written them. The
        blocking repos get lifecycle_attention naming what waits for them.

        A decidable orphan is swept only when git proves it gone (ADR-0057
        phase 2, no ratio, no approval): no checkout of a profile that owns
        it ships a manifest of its name in the raw HEAD tree
        (:meth:`_checkout_claim`); the children of a module-less name only
        when no checkout at the version does. The rest is kept
        (``orphans_kept`` / ``child_orphans_kept``, logged, reported by
        ``lifecycle-audit``), never an exit 3; ``allow_mass_retire`` sweeps it
        too.
        """
        sync_rows = self.store.repo_sync_state(self.v, conn=self.conn)
        blocking = [
            r for r in sync_rows
            if not r["synced"] and r["repo_id"] not in self._assumed_synced
        ]
        unsynced_profiles = {r["profile_name"] for r in blocking}
        unsynced_repo_ids = {r["repo_id"] for r in blocking}
        all_synced = not blocking
        repo_by_id = {r["repo_id"]: r for r in sync_rows}

        # Names step 1 retired: executed, their rows are retired and their
        # nodes gone (no-op subtraction); in a dry run both still exist and
        # must not be counted again as orphans.
        retired = set(self.report.retired)
        present = self.store.present_names(self.v, conn=self.conn) - retired
        unparseable = self.store.excluded_names(
            self.v, (EXCLUSION_UNPARSEABLE,), conn=self.conn,
        )
        orphans = [
            n for n in self.writer.orphan_module_names(self.v, present) if n not in retired
        ]
        self.report.orphans_unparseable = sorted(n for n in orphans if n in unparseable)
        orphans = [n for n in orphans if n not in unparseable]
        identity = self.writer.module_identity(self.v, orphans)
        decidable: list[str] = []
        for name in orphans:
            ident = identity.get(name, {})
            claims = sorted(set(ident.get("profile") or []) & unsynced_profiles)
            if ident.get("repo_id") in unsynced_repo_ids:
                claims = sorted(set(claims) | {
                    repo_by_id[ident["repo_id"]]["profile_name"],
                })
            if claims:
                self.report.orphans_deferred[name] = claims
            else:
                decidable.append(name)
        if self.report.orphans_deferred:
            deferred_profiles = {
                p for claims in self.report.orphans_deferred.values() for p in claims
            }
            for r in blocking:
                if r["profile_name"] in deferred_profiles:
                    n = sum(
                        1 for claims in self.report.orphans_deferred.values()
                        if r["profile_name"] in claims
                    )
                    self._attend(
                        r["repo_id"],
                        f"orphan sweep at {self.v}: {n} orphan module(s) of profile "
                        f"{r['profile_name']} kept until this repo is synced",
                    )

        orphan_set = set(orphans)
        child_keys = [
            n for n in self.writer.orphan_child_keys(self.v)
            if n not in present and n not in orphan_set and n not in unparseable
        ]
        child_names: list[str] = child_keys if all_synced else []
        if not all_synced and child_keys:
            self.report.child_orphans_deferred = sorted(child_keys)
            for r in blocking:
                self._attend(
                    r["repo_id"],
                    f"orphan sweep at {self.v}: the children of {len(child_keys)} "
                    f"module-less name(s) kept until every repo at this version is synced",
                )

        # Git evidence (ADR-0057 phase 2), no ratio and no approval: an orphan
        # is swept when no checkout of a profile that owns it ships a manifest
        # of its name in the raw HEAD tree; the children of a module-less name
        # when no checkout at the version does. Kept otherwise (a scan gap or
        # an unreadable checkout keeps the data, never an exit 3);
        # --allow-mass-retire sweeps those too.
        rows_by_profile: dict[str, list[Mapping]] = {}
        for r in sync_rows:
            rows_by_profile.setdefault(r["profile_name"], []).append(r)
        # A module a scan positively observed as not indexable (installable
        # False, license policy) still has its manifest in the tree, but the
        # ledger's excluded row is the evidence: "Exclusions leave through the
        # sweep" (ADR-0056 D8; 436 such flips at tvtmaaddons 19.0).
        exempt = self.store.excluded_names(self.v, conn=self.conn)
        kept: dict[str, str] = {}
        proven: list[str] = []
        for name in decidable:
            if name in exempt:
                proven.append(name)
                continue
            ident = identity.get(name, {})
            rows = [
                r for p in sorted(set(ident.get("profile") or []))
                for r in rows_by_profile.get(p, [])
            ]
            own = repo_by_id.get(ident.get("repo_id"))
            if own is not None and own not in rows:
                rows.append(own)
            why = self._checkout_claim(rows, name)
            if why is None:
                proven.append(name)
            else:
                kept[name] = why
        child_kept: dict[str, str] = {}
        child_proven: list[str] = []
        for name in child_names:
            why = None if name in exempt else self._checkout_claim(sync_rows, name)
            if why is None:
                child_proven.append(name)
            else:
                child_kept[name] = why
        if kept or child_kept:
            message = (
                f"orphan sweep at {self.v}: {len(kept)} orphan module(s) and the "
                f"children of {len(child_kept)} module-less name(s) are still shipped "
                "by a checkout's HEAD tree (or the checkout cannot be read)"
            )
            if self.allow_mass_retire:
                _logger.warning("reconcile %s: %s; swept anyway (--allow-mass-retire)",
                                self.v, message)
                proven.extend(kept)
                child_proven.extend(child_kept)
            else:
                self.report.orphans_kept = dict(sorted(kept.items()))
                self.report.child_orphans_kept = dict(sorted(child_kept.items()))
                sample = ", ".join(f"{n} [{w}]" for n, w in sorted(kept.items())[:5])
                _logger.warning(
                    "reconcile %s: %s; kept (reported by lifecycle-audit as "
                    "orphan_modules / child_orphans)%s", self.v, message,
                    f": {sample}" if sample else "",
                )
        decidable = sorted(proven)
        child_names = sorted(child_proven)
        self.report.orphan_candidates = list(decidable)
        self.report.child_orphan_candidates = list(child_names)
        if self.report.dry_run:
            for name in orphans:
                found = self._orphan_evidence(name, identity.get(name, {}), repo_by_id, present)
                if found is not None:
                    repo, _path, evidence, successor = found
                    self.report.orphan_evidence[name] = {
                        "repo_id": repo["repo_id"],
                        "removing_commit": {
                            "sha": evidence.sha, "date": evidence.date,
                            "subject": evidence.subject,
                        },
                        "successor": (
                            {"names": list(successor.names), "source": successor.source}
                            if successor else None
                        ),
                    }

        if not self.execute:
            self.report.orphans_swept.extend(decidable)
            self.report.child_orphans_swept.extend(child_names)
            self._embedding_orphans(present, unsynced_profiles, sync_rows, delete=False)
            return all_synced

        targets = sorted(set(decidable) | set(child_names))
        if targets:
            try:
                self._reset_dependents(set(decidable), set())
                result = _retrying(
                    "retire_modules[orphans]",
                    lambda: self.writer.retire_modules(
                        self.v, targets, run_started_at=self.run_started_at,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                self.report.errors["orphan_sweep"] = f"{type(exc).__name__}: {exc}"[:300]
                _logger.error("reconcile %s: orphan sweep failed: %s", self.v, exc)
                return all_synced
            self._count_deleted(result)
            skipped = set(result.get("skipped_recent") or [])
            for name in decidable:
                if name in skipped:
                    continue
                profiles = identity.get(name, {}).get("profile") or []
                try:
                    if profiles:
                        self._delete_embeddings(name, profiles)
                    self._record_orphan(name, identity.get(name, {}), repo_by_id, present)
                except Exception as exc:  # noqa: BLE001
                    self.report.errors[name] = f"{type(exc).__name__}: {exc}"[:300]
                    _logger.exception("reconcile %s: orphan %s cleanup incomplete", self.v, name)
                    continue
                self.report.orphans_swept.append(name)
            self.report.child_orphans_swept.extend(
                n for n in child_names if n not in skipped
            )
            if self.report.orphans_swept or self.report.child_orphans_swept:
                _logger.info(
                    "reconcile %s: orphan sweep removed %d module(s) %s and the "
                    "children of %d module-less name(s) %s",
                    self.v, len(self.report.orphans_swept),
                    ", ".join(self.report.orphans_swept),
                    len(self.report.child_orphans_swept),
                    ", ".join(self.report.child_orphans_swept),
                )
        self._embedding_orphans(present, unsynced_profiles, sync_rows, delete=True)
        return all_synced

    def _orphan_evidence(
        self, name: str, ident: Mapping, repo_by_id: Mapping[int, Mapping],
        present: set[str],
    ):
        """Git proof of how an orphan Module left the repo that last wrote it.

        Returns ``(repo row, repo-relative path, RemovalEvidence, ledger
        Successor | None)``, or None when the node has no registered repo with a
        checkout, or git has no deleting commit with a parent for its manifest.
        """
        repo = repo_by_id.get(ident.get("repo_id"))
        path = ident.get("path")
        if repo is None or not path or not repo.get("local_path"):
            return None
        local_path = str(repo["local_path"])
        if Path(path).is_absolute():
            try:
                path = str(Path(path).relative_to(local_path))
            except ValueError:
                return None
        evidence, successor = removal_evidence(
            local_path, path, _MANIFEST_CANDIDATES, present,
        )
        if evidence is None or evidence.parent_sha is None:
            return None
        ledger_successor = (
            LedgerSuccessor(successor.names, successor.source) if successor else None
        )
        if ledger_successor is None:
            declared = self.writer.modules_by_old_technical_name(
                self.v, [name], profiles=[repo["profile_name"]],
            ).get(name)
            if declared:
                ledger_successor = LedgerSuccessor(tuple(declared), SUCCESSOR_OLD_TECHNICAL_NAME)
        return repo, path, evidence, ledger_successor

    def _record_orphan(
        self, name: str, ident: Mapping, repo_by_id: Mapping[int, Mapping],
        present: set[str],
    ) -> None:
        """Ledger history for a swept node, when git can prove how it left."""
        found = self._orphan_evidence(name, ident, repo_by_id, present)
        if found is None:
            return
        repo, path, evidence, ledger_successor = found
        inserted = self.store.record_orphan_retired(
            repo["repo_id"], name,
            profile_name=repo["profile_name"],
            odoo_version=self.v,
            path=path,
            manifest_file=evidence.manifest_file,
            last_seen_sha=evidence.parent_sha,
            last_seen_at=evidence.date,
            evidence=RetireEvidence(evidence.sha, evidence.date, evidence.subject),
            successor=ledger_successor,
            head_sha=repo.get("head_sha"),
            conn=self.conn,
        )
        if inserted:
            self.report.ledger_orphan_rows += 1

    def _embedding_orphans(
        self, present: set[str], unsynced_profiles: set[str],
        sync_rows: Iterable[Mapping], *, delete: bool,
    ) -> None:
        """Orphan embedding groups: listed, then deleted when git proves them gone.

        A ``(module, profile)`` group no live owner accounts for (no Module node
        of that profile, no ``present`` ledger row) - the unit the sweep
        deletes, as Modules are for the orphan sweep - is judged by git
        (ADR-0057 phase 2), with no ratio and no approval:

        * precondition, the graph is healthy: every module a synced profile has
          ``present`` in the ledger has its Module node. A graph that lost
          nodes cannot tell an orphan from a live module whose node is gone, so
          every group is held (``embedding_orphans_held``, gate
          ``embedding_sweep:graph_unhealthy``, attention on the repos of the
          held profiles - or on every repo of the version when none of them has
          a repo at it - exit 3: OSM no longer reflects those modules and the
          unchanged skip does not re-write them);
        * then a group goes when no checkout of its profile at the version
          ships a manifest of the module in its raw HEAD tree; otherwise it is
          kept (``embedding_orphans_kept``, reported by ``lifecycle-audit``).

        ``allow_mass_retire`` (emergency bypass) deletes every orphan group.
        """
        from src.indexer.writer_pgvector import embedding_groups
        node_profiles = self.writer.module_profiles(self.v)
        pairs = self.store.present_pairs(self.v, conn=self.conn)
        live = {(m, p) for m, profiles in node_profiles.items() for p in profiles} | pairs
        with self._vec_conn() as conn:
            all_groups = embedding_groups(conn, self.v)
        groups = [
            g for g in all_groups
            if (g[0], g[1]) not in live and g[1] not in unsynced_profiles
        ]
        if not groups:
            return
        repo_rows = list(sync_rows)
        synced_profiles = {r["profile_name"] for r in repo_rows} - unsynced_profiles
        # A Module node of any profile counts (a node whose profile list is
        # empty, F24, is not lost); names the caller's runs write before this
        # reconcile (``assume_written``, the dry-run audit) are not lost either.
        candidates = {
            m for m, p in pairs
            if p in synced_profiles and m not in node_profiles
            and m not in self.report.retired and m not in self.assume_written
        }
        lost = sorted(candidates - set(self.writer.module_identity(self.v, candidates)))
        row_total = sum(n for _m, _p, n in groups)
        if lost and not self.allow_mass_retire:
            self.report.gates_tripped.append("embedding_sweep:graph_unhealthy")
            self.report.embedding_orphans_held = groups
            profiles = sorted({p for _m, p, _n in groups})
            lost_set = set(lost)
            # The profiles that ship the modules whose node is gone: their
            # repos must re-write them (a --full run of one of them reconciles
            # this version too).
            lost_profiles = sorted({p for m, p in pairs if m in lost_set and p in synced_profiles})
            targets = [
                r for r in repo_rows
                if r["profile_name"] in profiles or r["profile_name"] in lost_profiles
            ]
            if not targets:
                # No repo of a held profile at this version (its rows are
                # leftovers): the version's repos carry the attention so
                # the exit-3 run always names what holds it (#381 F3).
                targets = repo_rows
            run_profile = min(
                lost_profiles or [r["profile_name"] for r in targets], default=None,
            )
            self.report.embedding_sweep_run_profile = run_profile
            sample = ", ".join(lost[:5]) + (f", ... {len(lost) - 5} more" if len(lost) > 5 else "")
            text = (
                f"embedding sweep at {self.v}: {len(groups)} orphan embedding group(s) "
                f"({row_total} rows) of profile(s) {', '.join(profiles)} kept: "
                f"{len(lost)} module(s) present in the ledger have no graph node "
                f"({sample}), so orphans cannot be told from live modules"
                + embedding_sweep_hint(self.v, run_profile)
            )
            _logger.warning("reconcile %s: %s", self.v, text)
            for r in targets:
                self._attend(r["repo_id"], text)
            return
        rows_by_profile: dict[str, list[Mapping]] = {}
        for r in repo_rows:
            rows_by_profile.setdefault(r["profile_name"], []).append(r)
        doomed: list[tuple[str, str, int]] = []
        kept: list[tuple[str, str, int]] = []
        exempt = self.store.excluded_names(self.v, conn=self.conn)
        for g in groups:
            if self.allow_mass_retire or g[0] in exempt or self._checkout_claim(
                rows_by_profile.get(g[1], []), g[0],
            ) is None:
                doomed.append(g)
            else:
                kept.append(g)
        if kept:
            self.report.embedding_orphans_kept = kept
            _logger.warning(
                "reconcile %s: kept %d orphan embedding group(s) whose module a checkout "
                "of the profile still ships (reported by lifecycle-audit): %s",
                self.v, len(kept), ", ".join(f"{m}/{p}" for m, p, _n in kept[:10]),
            )
        if self.allow_mass_retire and lost:
            _logger.warning(
                "reconcile %s: %d module(s) present in the ledger have no graph node; "
                "orphan embedding groups deleted anyway (--allow-mass-retire)",
                self.v, len(lost),
            )
        self.report.embedding_orphans = doomed
        if not delete:
            return
        for module, profile, n in doomed:
            try:
                self._delete_embeddings(module, [profile], expected=n)
            except Exception as exc:  # noqa: BLE001
                self.report.errors[f"embeddings:{module}:{profile}"] = (
                    f"{type(exc).__name__}: {exc}"[:300]
                )
        if doomed:
            _logger.info(
                "reconcile %s: deleted %d orphan embedding group(s)", self.v, len(doomed),
            )

    @contextmanager
    def _vec_conn(self):
        if self.conn is not None:
            yield self.conn
            return
        from src.db.pg import get_pool
        with get_pool().checkout() as conn:
            yield conn

    # --- 2b. residue of removed repos ----------------------------------------

    def sweep_removed_repo_residue(
        self, basenames: set[str], removed_repo_ids: set[int],
        removed_profiles: set[str],
    ) -> None:
        """Retire Module nodes a removed repo wrote that the ledger never recorded.

        A repo indexed before the ledger existed (or whose rows were lost) left
        Module nodes with ``Module.repo`` = its basename and no ``present`` row
        anywhere. A basename is a directory name and collides across profiles
        (``<base>/<profile>/odoo``), so a node is residue of the removed repos
        only when it also belongs to them: one of its ``Module.profile`` entries
        is a removed repo's profile, or it has no profile and its ``repo_id`` is
        a removed repo. Another tenant's node is never examined, retired or
        reported. A residue node is retired when no repo that could still ship
        it is unsynced (the orphan-sweep attribution rule, with the removed
        repos themselves not counted as blockers); otherwise it is kept and
        listed in ``orphans_deferred``. No checkout evidence is asked for: removing every
        module of the repo is what the operator asked for.
        """
        if not basenames or not (removed_profiles or removed_repo_ids):
            return
        sync_rows = self.store.repo_sync_state(self.v, conn=self.conn)
        blocking = [
            r for r in sync_rows
            if not r["synced"] and r["repo_id"] not in removed_repo_ids
        ]
        unsynced_profiles = {r["profile_name"] for r in blocking}
        blocking_by_id = {r["repo_id"]: r for r in blocking}

        present = self.store.present_names(self.v, conn=self.conn)
        orphans = sorted({
            name
            for basename in sorted(basenames)
            for name in self.writer.orphan_module_names(self.v, present, repo=basename)
        })
        if not orphans:
            return
        identity = self.writer.module_identity(self.v, orphans)

        def belongs(ident: Mapping) -> bool:
            profiles = set(ident.get("profile") or [])
            if profiles:
                return bool(profiles & removed_profiles)
            return ident.get("repo_id") in removed_repo_ids

        orphans = [n for n in orphans if belongs(identity.get(n, {}))]
        decidable: list[str] = []
        for name in orphans:
            ident = identity.get(name, {})
            claims = set(ident.get("profile") or []) & unsynced_profiles
            if ident.get("repo_id") in blocking_by_id:
                claims.add(blocking_by_id[ident["repo_id"]]["profile_name"])
            if claims:
                self.report.orphans_deferred[name] = sorted(claims)
            else:
                decidable.append(name)
        if not self.execute or not decidable:
            self.report.orphans_swept.extend(decidable)
            return
        try:
            self._reset_dependents(set(decidable), set())
            result = _retrying(
                "retire_modules[removed repo residue]",
                lambda: self.writer.retire_modules(
                    self.v, decidable, run_started_at=self.run_started_at,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            self.report.errors["removed_repo_residue"] = f"{type(exc).__name__}: {exc}"[:300]
            _logger.error("reconcile %s: removed-repo residue not retired: %s", self.v, exc)
            return
        self._count_deleted(result)
        skipped = set(result.get("skipped_recent") or [])
        for name in decidable:
            if name in skipped:
                self.report.skipped_recent.append(name)
                continue
            try:
                self._delete_embeddings(name, identity.get(name, {}).get("profile") or [])
            except Exception as exc:  # noqa: BLE001
                self.report.errors[name] = f"{type(exc).__name__}: {exc}"[:300]
                continue
            self.report.orphans_swept.append(name)

    # --- 3. version-wide GCs ---------------------------------------------------

    def global_gcs(self, run_dep_stub_gc: bool) -> None:
        if not self.execute:
            return
        gc = self.report.gc
        gc["asset_bundles"] = _retrying(
            "gc_orphan_asset_bundles", lambda: self.writer.gc_orphan_asset_bundles(self.v),
        )
        # The shared bundles that survive follow their live contributors
        # (ADR-0057 R9): a retired, moved or merged-away module leaves neither
        # its profile nor its name on them.
        reset_bundles = getattr(self.writer, "reconcile_asset_bundle_owners", None)
        if callable(reset_bundles):
            try:
                gc["asset_bundle_owners"] = _retrying(
                    "reconcile_asset_bundle_owners", lambda: reset_bundles(self.v),
                )
            except Exception as exc:  # noqa: BLE001 - hygiene, never fails the run
                self.report.errors["reconcile_asset_bundle_owners"] = (
                    f"{type(exc).__name__}: {exc}"[:300]
                )
                _logger.error("reconcile %s: asset bundle owner reset failed: %s",
                              self.v, exc)
        # The GC DETACH DELETEs every placeholder with its edges: first move the
        # edges whose real target was indexed since (a parent of another repo,
        # a record-form QWeb base), or they are lost until their module is
        # re-parsed. If the relink fails the GC is skipped this run - the
        # placeholders (invisible to readers) wait for the next one.
        try:
            relinked = _retrying(
                "relink_unresolved_placeholders",
                lambda: self.writer.relink_unresolved_placeholders(self.v),
            )
        except Exception as exc:  # noqa: BLE001 - never lose edges to the GC
            self.report.errors["relink_unresolved_placeholders"] = (
                f"{type(exc).__name__}: {exc}"[:300]
            )
            _logger.error(
                "reconcile %s: placeholder relink failed, placeholder GC skipped: %s",
                self.v, exc,
            )
        else:
            gc["placeholder_edges_relinked"] = sum((relinked or {}).values())
            placeholders = _retrying(
                "gc_unresolved_placeholders",
                lambda: self.writer.gc_unresolved_placeholders(self.v),
            )
            gc["unresolved_placeholders"] = sum((placeholders or {}).values())
        if run_dep_stub_gc:
            gc["dep_stubs"] = _retrying(
                "gc_null_repo_dep_stubs", lambda: self.writer.gc_null_repo_dep_stubs(self.v),
            )

    def relink_inherits(self) -> None:
        """Re-MERGE same-name INHERITS edges once anything was retired or re-owned.

        DETACH DELETE of a retired definer drops its extenders' edges (review
        L3); this runs whenever the reconcile deleted or re-owned a node,
        independent of the sweep, so a skip night that still decides pending
        names never leaves the topology broken.
        """
        if not self.execute or not self.report.deleted_anything:
            return
        self.report.gc["inherits_relinked"] = _retrying(
            "reconcile_same_name_inherits",
            lambda: self.writer.reconcile_same_name_inherits(self.v),
        )


def reconcile_version(
    odoo_version: str,
    *,
    writer: IndexWriterProtocol,
    run_started_at,
    store: ModulePresenceStore | None = None,
    retire: bool = True,
    allow_mass_retire: bool = False,
    advance_presence: Mapping[int, str] | None = None,
    global_gc: bool | None = None,
    sweep: bool = True,
    dry_run: bool = False,
    conn=None,
    assume_written: Iterable[str] = (),
    observed_heads: Mapping[int, str] | None = None,
) -> ReconcileReport:
    """Decide and execute every pending module retirement at *odoo_version*.

    Args:
        odoo_version:      the module key version.
        writer:            open Neo4j writer.
        run_started_at:    aware start of the run on the Neo4j clock
                           (``writer.server_now()`` taken before the first repo
                           was indexed); a node re-written after it is never
                           deleted.
        store:             ledger store (default: on the shared pool).
        retire:            False (``--no-retire``) decides nothing and deletes
                           nothing; pending rows stay pending.
        allow_mass_retire: emergency bypass - also delete what git cannot prove
                           gone (kept orphans, kept embedding groups, a held
                           embedding sweep, the kept part of a shared-module
                           prune). Never G-A, which is a per-repo gate
                           evaluated by the index path.
        advance_presence:  ``{repo_id: head}`` of repos the index path held
                           back ONLY because they had pending names; their
                           ``presence_head_sha`` advances to *head* once none of
                           their names is pending any more (review H1).
        global_gc:         run ``gc_null_repo_dep_stubs``. None = only when
                           every registered repo at the version is synced (a
                           single-profile run cannot know other profiles are
                           done); ``index_all`` passes True after all workers
                           joined.
        sweep:             run the orphan sweep and the version-wide GCs. The
                           callers pass False when no repo at the version was
                           scanned this run (every repo took the unchanged
                           skip): nothing new can have become an orphan, so the
                           skip night stays cheap (ADR-0007). Pending names are
                           decided either way, and the INHERITS re-link runs
                           whenever a node was deleted or re-owned.
        dry_run:           compute the report without the lock, deleting and
                           writing nothing. The decisions are those of an
                           executed run: names step 1 would retire are not
                           counted as orphans, and repos in *advance_presence*
                           whose pending names would all be resolved count as
                           synced for the sweep (``lifecycle-audit``).
        observed_heads:    ``{repo_id: head}`` of repos whose run observed
                           *head* but kept ``repos.head_sha`` back (an
                           unrecorded cross-repo propagation): the
                           ``state_changed_sha`` of a name they retire.
        assume_written:    module names the caller's runs write before this
                           reconcile although their nodes do not exist yet
                           (the dry-run audit, which writes nothing); the
                           graph-health check of the embedding sweep does not
                           count them as lost.
        conn:              an autocommit connection the caller owns (not from
                           the shared pool) to hold the ledger lock and run
                           every ledger / embeddings statement on. None = one
                           pooled connection for the whole call. Either way the
                           lock holder holds exactly one connection; the only
                           other pool use is a few brief ``repo_store()`` calls.

    Returns a :class:`ReconcileReport`. Raises only when the ledger lock cannot
    be acquired (``LifecycleLockTimeout``) or the ledger is unreachable;
    per-name failures are reported in ``errors`` and left pending.
    """
    if store is None:
        from src.db.pg import get_pool
        store = ModulePresenceStore(get_pool())
    report = ReconcileReport(
        odoo_version=odoo_version, dry_run=dry_run, retire_enabled=retire,
    )
    lock = nullcontext(conn) if dry_run else store.version_lock(odoo_version, conn=conn)
    with lock as conn:
        rec = _Reconciler(
            odoo_version, writer=writer, store=store, conn=conn,
            run_started_at=run_started_at, retire=retire,
            allow_mass_retire=allow_mass_retire, dry_run=dry_run, report=report,
            assume_written=assume_written,
        )
        rec.observed_heads = dict(observed_heads or {})
        rec.pending()
        rec.drop_excluded_owners()
        rec.advance_presence(advance_presence or {})
        rec.resolve_prune_deferrals()
        rec.prune_shared()
        if retire and sweep:
            all_synced = rec.sweep()
            rec.global_gcs(all_synced if global_gc is None else global_gc)
        rec.relink_inherits()
        rec.flush_attention()

    for key in ("retired", "owner_dropped", "skipped_recent", "orphans_swept",
                "child_orphans_swept", "prune_rewrites"):
        setattr(report, key, sorted(set(getattr(report, key))))
    _logger.info(
        "reconcile %s: retired %d, owner dropped %d, undecidable %d, blocked %d, "
        "orphans swept %d (deferred %d), child orphans %d (deferred %d), "
        "embedding orphan groups %d%s",
        odoo_version, len(report.retired), len(report.owner_dropped),
        len(report.undecidable), len(report.blocked), len(report.orphans_swept),
        len(report.orphans_deferred), len(report.child_orphans_swept),
        len(report.child_orphans_deferred),
        len(report.embedding_orphans),
        " (dry run)" if dry_run else ("" if retire else " (--no-retire)"),
    )
    return report


def reconcile_removed_repos(
    odoo_version: str,
    *,
    writer: IndexWriterProtocol,
    store: ModulePresenceStore,
    conn,
    run_started_at,
    names: Iterable[str],
    basenames: Iterable[str],
    removed_repo_ids: Iterable[int],
    removed_profiles: Iterable[str],
) -> ReconcileReport:
    """Decide the names of repos that are being removed (Web UI repo/profile delete).

    The caller has flagged every ledger row of the removed repos
    ``retire_pending`` (``ModulePresenceStore.mark_repo_removed``), holds
    ``retire:<odoo_version>`` on *conn* (``store.version_lock``), and deletes the
    repos rows only after this returns (review H3), so ownership is read from
    the ledger while the rows still name their repo. Per name *names* (the
    flagged names at this version), exactly as :func:`reconcile_version`
    decides them: a name another repo still ships keeps its node with that
    repo as the only owner (``drop_module_owner``; only the departing profiles'
    embeddings are deleted); a name nobody else ships is retired with its
    subtree and embeddings; a name an unsynced repo may still ship stays
    pending (``undecidable``). Then :meth:`_Reconciler.sweep_removed_repo_residue`
    retires the removed repos' Module nodes the ledger never recorded
    (*basenames* = their ``Module.repo`` values, restricted to nodes of
    *removed_profiles* / *removed_repo_ids* - basenames collide across profiles).

    Unlike :func:`reconcile_version` there is no version-wide orphan sweep and
    no version-wide GC (the request must stay short; the next index run at the
    version does both); only the same-name INHERITS re-link runs when a node
    was deleted (review L3). Rows left pending (undecidable, error,
    ``skipped_recent``) keep their ``repo_removed`` reason and are decided by the
    next reconcile, also after the repos row is gone (``repo_id`` NULL).
    """
    report = ReconcileReport(odoo_version=odoo_version)
    with store.version_lock(odoo_version, conn=conn) as locked:
        rec = _Reconciler(
            odoo_version, writer=writer, store=store, conn=locked,
            run_started_at=run_started_at, retire=True, allow_mass_retire=False,
            dry_run=False, report=report,
        )
        rec.pending(only_names=set(names))
        rec.resolve_prune_deferrals()
        rec.sweep_removed_repo_residue(
            set(basenames), set(removed_repo_ids), set(removed_profiles),
        )
        rec.relink_inherits()
        rec.flush_attention()

    for key in ("retired", "owner_dropped", "skipped_recent", "orphans_swept"):
        setattr(report, key, sorted(set(getattr(report, key))))
    _logger.info(
        "reconcile %s (repo removal %s): retired %d, owner dropped %d, undecidable %d, "
        "residue retired %d (deferred %d), errors %d",
        odoo_version, ", ".join(sorted(set(basenames))), len(report.retired),
        len(report.owner_dropped), len(report.undecidable), len(report.orphans_swept),
        len(report.orphans_deferred), len(report.errors),
    )
    return report
