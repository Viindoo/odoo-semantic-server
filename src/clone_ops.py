# SPDX-License-Identifier: AGPL-3.0-or-later
# src/clone_ops.py
"""Clone or refresh ONE registered repo - the core shared by the on-demand
cloner (``python -m src.cloner``, Web UI clone / clone-all) and the nightly
indexer (``pipeline_repo._ensure_repo_checkout``, issue #383 item 2).

One implementation, so the two paths cannot diverge on the clone lifecycle,
the lock or the SSH credential handling:

- the per-repo Postgres advisory lock (:func:`repo_git_lock`, ADR-0035 D2) is
  held around every mutating git op; contention raises :class:`RepoGitLockBusy`
  (a ``RuntimeError``), at once or after the wait the caller asks for. A second
  lock keyed by the clone DIRECTORY (:func:`checkout_dir_lock`) is held inside
  it while a clone directory is filled: rows of different profiles may map to
  one directory (a freed profile name), and their per-repo locks do not
  serialize them;
- a clone directory is a row's checkout when the row recorded it and has used it:
  its clone finished there (``clone_status`` ``cloned``) or it was indexed from
  there (``last_indexed_at``), see :func:`records_checkout`. A row that has done
  neither found the directory there: it was cloned with another row's SSH key;
- a clone is made next to its directory and moved there when it is complete, so
  what is in a clone directory is never half a clone, and a clone that fails
  leaves the disk as it was. What another row records is never touched; what no
  row records is replaced that way, never adopted;
- which hosts OSM talks to is ``git_utils.git_host_problem``, asked before every
  clone and every fetch into a clone directory (ADR-0035 D7);
- the SSH key comes from the shared SSOT ``src.ssh_key_resolve`` (FERNET
  decrypt in ``src.crypto``); ``src.git_utils.clone_repo`` /
  ``refresh_repo`` pass it through ``GIT_SSH_COMMAND`` with the pinned
  ``known_hosts`` and ``StrictHostKeyChecking=yes`` (ADR-0008 / ADR-0035);
- ``repos.clone_status``: ``pending`` while a clone is made, then ``cloned``
  (with ``local_path`` = the directory), written under the locks once the clone
  is in place, or ``error`` + ``clone_error_msg``. A failed fetch leaves the row
  as it is: its checkout is still there. A busy lock writes nothing: the holder
  owns the row;
- ``repos.head_sha`` is cleared when another URL or branch comes into a row's
  checkout: what was indexed is not what is there, so the next index is full;
- the reason of a failure is :func:`failure_reason` (git's own line), and the
  repo's clone log holds the latest clone or fetch, whoever made it
  (:func:`record_attempt`);
- whether a row has a checkout and whether OSM will make one is answered by
  :func:`checkout_state` from the row and the disk, for every reader.

Layering: a leaf below the indexer and the Web UI. It imports
``src.git_utils``, ``src.ssh_key_resolve`` and (lazily) ``src.db.pg`` only,
so ``src/indexer`` may import it (tests/test_pipeline_import_discipline.py).
"""
from __future__ import annotations

import functools
import hashlib
import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from src import job_logs
from src.git_utils import (
    checked_out_branch,
    clone_repo,
    clones_base_dir,
    default_clone_dir,
    git_failure_reason,
    git_host_problem,
    is_ssh_url,
    name_checked_out_branch,
    redact_url_secrets,
    refresh_repo,
)
from src.ssh_key_resolve import SshKeyUnavailable, resolve_ssh_key_pem

_logger = logging.getLogger(__name__)

# clone_status of a row whose latest clone finished (see records_checkout).
STATUS_CLONED = "cloned"

# The checkout of a repo, as :func:`checkout_state` answers it. ``cloning`` is
# the fourth value of the repo listing: a git operation holds the repo's lock,
# which only a database connection can see.
CHECKOUT_PRESENT = "present"
CHECKOUT_MISSING = "missing"
CHECKOUT_UNAVAILABLE = "unavailable"
CHECKOUT_CLONING = "cloning"

OUTCOME_CLONED = "cloned"
OUTCOME_REFRESHED = "refreshed"
OUTCOME_PRESENT = "present"
OUTCOME_BUSY = "busy"
OUTCOME_FAILED = "error"
OUTCOME_MISCONFIGURED = "misconfigured"

# Bound of ``repos.clone_error_msg`` (the cloner always wrote 500 chars).
_ERROR_MSG_LIMIT = 500


class RepoGitLockBusy(RuntimeError):
    """Another worker holds the per-repo git lock (a clone or fetch is running)."""


class CheckoutRefused(Exception):
    """OSM does not clone or fetch this repository; the message says why."""


def repo_lock_id(repo_id: int) -> int:
    """31-bit Postgres advisory lock id of a repo (ADR-0035 D2).

    Namespace ``osm-repo-`` (the profile lock uses ``odoo-semantic-``), so the
    two key spaces never collide even for a profile named like a repo id.
    """
    return int(hashlib.md5(f"osm-repo-{repo_id}".encode()).hexdigest(), 16) % (2**31)


@contextmanager
def _git_lock(pg_conn, lock_id: int, what: str, wait_seconds: float):
    from src.db.pg import advisory_lock

    for budget in (0.0, wait_seconds) if wait_seconds > 0 else (0.0,):
        if budget:
            _logger.info(
                "%s: another git operation is running; waiting for it (at most %gs)",
                what, budget,
            )
        with advisory_lock(pg_conn, lock_id, wait_seconds=budget) as acquired:
            if acquired:
                yield
                return
    raise RepoGitLockBusy(
        f"Git mutation already in progress for {what} "
        f"(Postgres advisory lock {lock_id} held). "
        "Wait for the other worker to finish."
    )


@contextmanager
def repo_git_lock(pg_conn, repo_id: int, *, wait_seconds: float = 0.0):
    """Per-repo advisory lock guarding mutating git ops (clone, fetch, reset).

    Keyed by repo id, so different repos run in parallel. Read-only git ops
    (rev-parse, diff, ls-tree) never take it. Raises :class:`RepoGitLockBusy`
    when another worker still holds it after *wait_seconds*.
    """
    with _git_lock(pg_conn, repo_lock_id(repo_id), f"repo id={repo_id}", wait_seconds):
        yield


def checkout_dir_lock_id(target_dir: Path | str) -> int:
    """31-bit advisory lock id of a clone directory (namespace ``osm-clonedir-``,
    disjoint from the repo and profile lock key spaces)."""
    resolved = Path(target_dir).expanduser().resolve()
    key = f"osm-clonedir-{resolved}"
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % (2**31)


@contextmanager
def checkout_dir_lock(pg_conn, target_dir: Path | str, *, wait_seconds: float = 0.0):
    """Advisory lock on one clone directory (held inside the repo lock).

    Raises :class:`RepoGitLockBusy` when another worker still holds it after
    *wait_seconds* - a clone of another repo that maps to the same directory is
    running.
    """
    with _git_lock(
        pg_conn, checkout_dir_lock_id(target_dir), f"clone directory {target_dir}",
        wait_seconds,
    ):
        yield


def is_managed_clone_dir(local_path: str | Path | None) -> bool:
    """True when *local_path* is ``<clones>/<a profile>/<a repository>``: a
    directory OSM fills itself. Under any profile name (a rename keeps the paths
    recorded under the old one) and any repository name (an edited URL keeps its
    path), also when an operator moved it to another disk and left a symlink.
    False for a checkout registered by path."""
    if not local_path:
        return False
    named = Path(os.path.abspath(Path(local_path).expanduser()))
    try:
        return named.parent.parent.resolve() == clones_base_dir().resolve() or (
            _lies_in_clones_base(named)
        )
    except (OSError, RuntimeError):  # unreadable, or a symlink loop
        return False


def _lies_in_clones_base(path: Path) -> bool:
    return path.resolve().parent.parent == clones_base_dir().resolve()


def records_checkout(repo: Mapping) -> bool:
    """True when the directory at the row's ``local_path`` is its own: its clone
    finished there, or it was indexed from there.

    ``local_path`` alone proves nothing: a registration records the directory the
    clone will go to. ``clone_status`` alone says how the latest attempt ended,
    not that there was no earlier one.
    """
    return repo.get("clone_status") == STATUS_CLONED or repo.get("last_indexed_at") is not None


def checkout_state(repo: Mapping) -> str:
    """Is there a checkout of the row, and if not, will OSM make one? The one
    answer, read by the index run, clone-all, ``clone-profile``, the lifecycle
    audit and reconcile, and the repo listing. *repo* has the ``repos`` columns
    ``local_path``, ``clone_status``, ``last_indexed_at`` and ``url``.

    A path registered by hand is its admin's: ``present`` when the directory is
    there, else ``unavailable``.

    In OSM's clones folder (or without a path):

    - the row does not record the directory (:func:`records_checkout`):
      ``missing``, the next index run (or clone-all) clones it;
    - it does and the directory holds a clone of its URL: ``present``;
    - of another URL (the row was edited): ``missing``;
    - the directory is gone or empty: ``unavailable`` for a ``cloned`` row. OSM
      does not clone it by itself - a missing mount must not be replaced by a
      fresh clone. ``missing`` for any other.
    """
    path = repo.get("local_path")
    if path and not is_managed_clone_dir(path):
        return CHECKOUT_PRESENT if _is_dir(path) else CHECKOUT_UNAVAILABLE
    if not records_checkout(repo):
        return CHECKOUT_MISSING
    if not path or not _is_dir(path, with_content=True):
        return (
            CHECKOUT_UNAVAILABLE if repo.get("clone_status") == STATUS_CLONED
            else CHECKOUT_MISSING
        )
    origin = _origin_url(Path(path).expanduser())
    if origin is not None and origin != (repo.get("url") or "").strip():
        return CHECKOUT_MISSING
    return CHECKOUT_PRESENT


def has_checkout(repo: Mapping) -> bool:
    """:func:`checkout_state` is ``present``: there is a directory to read."""
    return checkout_state(repo) == CHECKOUT_PRESENT


def _is_dir(path: str | Path, *, with_content: bool = False) -> bool:
    path = Path(path).expanduser()
    try:
        return path.is_dir() and (not with_content or any(path.iterdir()))
    except OSError:
        return False


def _origin_url(target_dir: Path) -> str | None:
    """``remote.origin.url`` of the clone in *target_dir*, or None when git
    cannot read it."""
    config = target_dir / ".git" / "config"
    try:
        stat = config.stat()
        return _read_origin(str(config), stat.st_ino, stat.st_mtime_ns, stat.st_size)
    except (subprocess.SubprocessError, OSError):
        return None


@functools.lru_cache(maxsize=1024)
def _read_origin(config: str, *_version: int) -> str | None:
    """Kept per version of the file: the repo listing asks for every row, often."""
    result = subprocess.run(
        ["git", "config", "--file", config, "--get", "remote.origin.url"],
        capture_output=True, text=True, timeout=30,
    )
    return result.stdout.strip() or None if result.returncode == 0 else None


def recorded_by_another(repo: dict, directory: str | Path) -> int | None:
    """The id of another row that records *directory* as its checkout, or None.

    When both rows record it, it belongs to the one registered first: the later
    one found it there.
    """
    from src.db.pg import repo_store

    wanted = Path(directory).expanduser().resolve()

    def records(row: dict) -> bool:
        path = row.get("local_path")
        return (
            records_checkout(row)
            and bool(path) and Path(path).expanduser().resolve() == wanted
        )

    mine = records(repo)
    for row in repo_store().list_repos():
        if row["id"] != repo["id"] and records(row) and not (mine and row["id"] > repo["id"]):
            return row["id"]
    return None


def _why_not_cloned(repo: dict, profile_name: str) -> str | None:
    """Why no clone of *repo* can be tried until somebody edits it (or a
    setting), or None."""
    url = repo.get("url") or ""
    try:
        default_clone_dir(profile_name, url)
    except ValueError as exc:
        return failure_reason(exc)
    if is_ssh_url(url) and repo.get("ssh_key_id") is None:
        return "SSH URL but no ssh_key_id"
    return git_host_problem(url)


# Names, next to a repo's clone directory, of the clone being made and of what it
# replaces. No clone directory has a ":" in its name (git_utils._clone_name), so
# neither is ever one; the repo id finds them again whatever the URL became.
_CLONING = "{}:cloning"
_REPLACED = "{}:replaced"


def _remove_leftovers(repo_id: int) -> None:
    """Remove what a killed clone of the repo left. The caller holds its lock."""
    for name in (_CLONING, _REPLACED):
        for left in clones_base_dir().glob(f"*/{name.format(repo_id)}"):
            _remove(left)


def _remove(directory: Path) -> None:
    try:
        shutil.rmtree(directory)
    except FileNotFoundError:
        pass
    except OSError as exc:
        _logger.warning("cannot remove %s: %s", directory, exc)


def _clone_into_place(repo: dict, target_dir: Path, *, private_key_pem: bytes | None) -> None:
    """Clone *repo* next to *target_dir* and, once it is complete, put it there in
    place of whatever is. Nothing at *target_dir* changes when this raises. The
    caller holds both locks and has checked that no other row records it.
    """
    replaces = target_dir.is_symlink() or target_dir.exists()
    if replaces and (target_dir.is_symlink() or not _lies_in_clones_base(target_dir)):
        raise CheckoutRefused(
            f"{target_dir} is not a plain directory of the clones folder; OSM does "
            "not replace it"
        )
    cloning = target_dir.with_name(_CLONING.format(repo["id"]))
    replaced = target_dir.with_name(_REPLACED.format(repo["id"]))
    try:
        clone_repo(repo["url"], repo["branch"], cloning, private_key_pem=private_key_pem)
        if replaces:
            _logger.warning(
                "Replacing %s: it is no clone of repo id=%s at its URL, and no other "
                "repository records it", target_dir, repo["id"],
            )
            target_dir.rename(replaced)
        try:
            cloning.rename(target_dir)
        except OSError:
            if replaces:
                replaced.rename(target_dir)
            raise
    finally:
        _remove(cloning)
    _remove(replaced)


def _remove_previous(
    repo: dict, previous: Path, target_dir: Path,
    dir_lock: Callable[[Path], AbstractContextManager],
) -> None:
    """The repo's clone is in place at *target_dir*: remove the clone directory its
    row recorded before, under another name, unless another row records it. Never
    raises. The caller holds the repo lock and no directory lock."""
    if (
        previous.is_symlink() or not previous.exists() or not _lies_in_clones_base(previous)
        or previous.resolve() == target_dir.resolve()
    ):
        return
    try:
        # A clone of another repo may be going there.
        with dir_lock(previous):
            if recorded_by_another({"id": repo["id"]}, previous) is None:
                _logger.warning(
                    "Removing %s: repo id=%s is now cloned at %s, and no other repository "
                    "records it", previous, repo["id"], target_dir,
                )
                _remove(previous)
    except RepoGitLockBusy:
        _logger.warning("%s is left on disk: a clone of another repository uses it", previous)


def fetch_checkout(repo: dict, *, private_key_pem: bytes | None) -> None:
    """Bring the checkout at ``repo['local_path']`` to the tip of the registered
    branch, in place even when it was cloned at another one. The caller holds
    the repo lock.

    Raises what ``git_utils.refresh_repo`` raises, and :class:`CheckoutRefused`
    for a clone directory whose URL is on a host OSM does not talk to. A
    checkout registered by path is its admin's: neither its remote nor its
    branch name is OSM's to judge.
    """
    from src.db.pg import repo_store

    path, branch = Path(repo["local_path"]), repo["branch"]
    managed = is_managed_clone_dir(path)
    problem = git_host_problem(repo.get("url") or "") if managed else None
    if problem:
        raise CheckoutRefused(problem)
    if managed:
        _remove_leftovers(repo["id"])
    refresh_repo(path, branch, private_key_pem=private_key_pem)
    if other_branch_on_disk(repo) is not None:
        # Before the checkout stops saying that it held another branch.
        repo_store().reset_repo_head_sha(repo["id"])
        name_checked_out_branch(path, branch)


def other_branch_on_disk(repo: dict) -> str | None:
    """The branch a clone directory of OSM's holds when it is not the registered
    one: the row was edited and no fetch has succeeded since. Else None."""
    if not is_managed_clone_dir(repo.get("local_path")):
        return None
    on_disk = checked_out_branch(repo["local_path"])
    return on_disk if on_disk != repo.get("branch") else None


@dataclass(frozen=True)
class CloneOutcome:
    """What :func:`ensure_checkout` did. ``target_dir`` is the checkout
    directory (``repos.local_path`` after a success); ``error`` the one-line
    cause of a failure; ``repo`` the row as read under the lock, None when the
    lock was not taken."""

    outcome: str
    target_dir: Path
    error: str | None = None
    repo: dict | None = None

    @property
    def ok(self) -> bool:
        return self.outcome in (OUTCOME_CLONED, OUTCOME_REFRESHED, OUTCOME_PRESENT)


def failure_reason(exc: BaseException) -> str:
    """One line saying why a clone or fetch failed, as the repo's row shows it:
    git's own reason for a git failure, else the error; never a URL credential."""
    if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        text = git_failure_reason(exc)
    elif isinstance(exc, (CheckoutRefused, SshKeyUnavailable)):
        text = redact_url_secrets(" ".join(str(exc).split()))
    else:
        text = redact_url_secrets(" ".join(f"{type(exc).__name__}: {exc}".split()))
    return text[:_ERROR_MSG_LIMIT]


def record_attempt(
    repo: dict, action: str, *, failure: BaseException | str | None = None,
) -> None:
    """Make the repo's clone log tell about this *action* ('git clone', 'git
    fetch') on it: what git printed and how it ended.

    The log of one repository is what the Web UI shows on its row, so an index
    run or a command line clone replaces an older attempt's log. A cloner the
    Web UI spawned already writes into that file and is left alone. Never fails
    the clone: an unwritable log is a warning.
    """
    repo_id = repo.get("id")
    if repo_id is None:
        return
    path = job_logs.clone_log_path(repo_id)
    if job_logs.is_own_stderr(path):
        return
    output = getattr(failure, "stderr", None) or b""
    if isinstance(output, str):
        output = output.encode("utf-8", "replace")
    if failure is None:
        ending = "succeeded"
    else:
        reason = failure if isinstance(failure, str) else failure_reason(failure)
        ending = f"failed: {reason}"
    head = (
        f"{datetime.now(UTC).isoformat(timespec='seconds')} {action} of "
        f"{redact_url_secrets(repo.get('url') or '')} (branch {repo.get('branch')}), "
        "made by an index run or the command line\n"
    )
    try:
        with job_logs.open_clone_log(repo_id) as log_file:
            log_file.write(head.encode("utf-8"))
            log_file.write(
                redact_url_secrets(output.decode("utf-8", "replace")).encode("utf-8"),
            )
            log_file.write(f"{ending}\n".encode())
    except OSError as exc:
        _logger.warning("repo id=%s: cannot write its clone log %s: %s", repo_id, path, exc)


def ensure_checkout(
    repo: dict,
    *,
    profile_name: str,
    lock: Callable[[int], AbstractContextManager],
    dir_lock: Callable[[Path], AbstractContextManager],
    fetch_present: bool = True,
) -> CloneOutcome:
    """Clone *repo*, or fetch it when it already has a finished clone, and record
    the outcome on its ``repos`` row.

    *repo*: a ``repos`` row (``id``, ``url``, ``branch``, ``ssh_key_id``). It is
    read again under the lock: a worker that held the lock before may have
    cloned it. *profile_name*: the owning profile; a clone goes to
    ``git_utils.default_clone_dir(profile_name, url)``, as at registration.
    *lock*: ``lock(repo_id)`` -> the per-repo git lock context manager
    (:func:`repo_git_lock` on a connection the caller owns). *dir_lock*:
    ``dir_lock(target_dir)`` -> the clone-directory lock
    (:func:`checkout_dir_lock`), taken inside the repo lock. *fetch_present*
    False leaves a finished clone as it is (the index run fetches it itself).

    A finished clone takes the place of what is in the clone directory: the row's
    clone of a URL it no longer has, or a directory no row records
    (:func:`_clone_into_place`). The directory is left alone, and the clone
    refused, when another row records it as its checkout. The directory the row
    recorded before, when it had another name, goes then too
    (:func:`_remove_previous`).

    Outcomes: ``misconfigured`` (:func:`_why_not_cloned`: nothing run), ``busy``
    (either lock is held by another worker: nothing written), ``error`` (key
    resolution, decrypt or git failed, or the directory is another row's),
    ``cloned`` / ``refreshed`` / ``present``. A failure sets status ``error`` +
    message, except when the row keeps a finished clone. Never raises for a
    git, network, key or lock failure; a ``repos`` write failure propagates.
    """
    from src.db.pg import repo_store

    repo_id: int = repo["id"]

    def failed(
        row: dict, outcome: str, target_dir: Path, exc: BaseException | str,
        *, action: str = "git clone", keeps_checkout: bool = False,
    ) -> CloneOutcome:
        message = exc if isinstance(exc, str) else failure_reason(exc)
        if not keeps_checkout:
            repo_store().set_clone_status(repo_id, "error", error_msg=message)
        record_attempt(row, action, failure=exc)
        return CloneOutcome(outcome, target_dir, message, row)

    def run(row: dict) -> CloneOutcome:
        path = row.get("local_path")
        present = (
            is_managed_clone_dir(path)
            and has_checkout(row)
            and recorded_by_another(row, path) is None
        )
        # A renamed profile keeps the directory its rows recorded.
        target_dir = Path(path) if present else default_clone_dir(
            row.get("profile_name") or profile_name, row["url"],
        )
        with dir_lock(target_dir):
            if present and not fetch_present:
                return CloneOutcome(OUTCOME_PRESENT, target_dir, repo=row)
            action = "git fetch" if present else "git clone"
            try:
                if present:
                    fetch_checkout(row, private_key_pem=resolve_ssh_key_pem(row))
                    outcome = OUTCOME_REFRESHED
                else:
                    owner = recorded_by_another(row, target_dir)
                    if owner is not None:
                        raise CheckoutRefused(
                            f"clone directory {target_dir} is the checkout of another "
                            f"repository (id={owner}); register this one under a "
                            "profile of another name"
                        )
                    # The clone of a vanished checkout is the one that was indexed.
                    # Any other is not, or gets another name, which every indexed
                    # module carries.
                    same = checkout_state(row) == CHECKOUT_UNAVAILABLE and (
                        Path(path or "").name == target_dir.name
                    )
                    key = resolve_ssh_key_pem(row)
                    repo_store().set_clone_status(repo_id, "pending")
                    if not same:
                        repo_store().reset_repo_head_sha(repo_id)
                    _remove_leftovers(repo_id)
                    _clone_into_place(row, target_dir, private_key_pem=key)
                    repo_store().update_repo_local_path(repo_id, str(target_dir))
                    outcome = OUTCOME_CLONED
                # Under the locks: once they are free the row says what is there.
                repo_store().set_clone_status(repo_id, STATUS_CLONED)
            except Exception as exc:  # noqa: BLE001 - every failure is recorded
                return failed(
                    row, OUTCOME_FAILED, target_dir, exc, action=action, keeps_checkout=present,
                )
        record_attempt(row, action)
        if not present and path:
            _remove_previous(row, Path(path), target_dir, dir_lock)
        return CloneOutcome(outcome, target_dir, repo=row)

    def misconfigured(row: dict) -> CloneOutcome | None:
        # Not a transient error (the cloner exits 2 on it).
        name = row.get("profile_name") or profile_name
        problem = _why_not_cloned(row, name)
        if problem is None:
            return None
        return failed(
            row, OUTCOME_MISCONFIGURED, Path(), problem, keeps_checkout=has_checkout(row),
        )

    refused = misconfigured(repo)  # needs no lock
    if refused is not None:
        return refused
    try:
        with lock(repo_id):
            row = repo_store().get_repo_by_id(repo_id)
            if row is None:
                return CloneOutcome(
                    OUTCOME_FAILED, Path(), "the repository is not registered any more",
                )
            return misconfigured(row) or run(row)
    except RepoGitLockBusy as exc:
        return CloneOutcome(OUTCOME_BUSY, Path(), failure_reason(exc))
