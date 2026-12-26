# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git URL detection + SSH clone + refresh helpers.

Per ADR-0008: project-local known_hosts, GIT_SSH_COMMAND env, tempfile 0o600,
full clone (no --depth=1).

Per ADR-0035 D3: pre-pinned known_hosts for common forges (GitHub/GitLab/Bitbucket)
+ StrictHostKeyChecking=yes replaces accept-new (TOFU removed).

Per ADR-0035 D4: repo refresh = git fetch of the branch + git reset --hard
origin/<branch>.
Per ADR-0035 D7: ``git_host_problem`` is the one rule on which hosts OSM clones
and fetches from, and git follows no HTTP redirect.
Per ADR-0035 D6: stale .git/*.lock cleanup before retry after SIGKILL.

Scan-truth helpers (ADR-0056): ``list_tracked_manifests`` (the git-tracked
manifest set, submodules included), ``removing_commit`` (evidence for a
retired module) and ``head_matches_remote_branch`` (scan trust).
"""
import contextlib
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from src.constants import TIMEOUT_GIT_CLONE, TIMEOUT_GIT_DIFF

MANIFEST_FILENAMES: tuple[str, ...] = ("__manifest__.py", "__openerp__.py")

_logger = logging.getLogger(__name__)


def _resolved_clone_timeout() -> int:
    """Resolve the live git-clone subprocess timeout (WI-9 / ADR-0042).

    Reads ``indexer.git_clone_timeout_seconds`` directly from ``app_settings``
    (bypassing the catalogue fall-back in :func:`src.settings.get_setting`) so
    that ``TIMEOUT_GIT_CLONE`` remains the authoritative fallback when no
    overlay row is present — important for the timeout-defaults regression
    tests in ``tests/test_timeout_defaults.py`` which snapshot the constant
    without a DB pool.

    Falls back to :data:`TIMEOUT_GIT_CLONE` on any DB error (no pool, query
    failure, etc.).  Mirrors the pattern used by
    :func:`src.indexer.embedder._resolved_max_batch`.

    WI-R F-005: uses public :func:`src.settings.get_overlay_only`.
    """
    try:
        from src.settings import get_overlay_only
        value = get_overlay_only("indexer.git_clone_timeout_seconds")
        if value is None:
            return TIMEOUT_GIT_CLONE
        return int(value)
    except Exception:
        return TIMEOUT_GIT_CLONE

_SSH_URL_RE = re.compile(r"^(git@|ssh://)")
# git@host:path (scp form); the host may be a bracketed IPv6 address.
_SCP_URL_RE = re.compile(r"^git@(\[[0-9A-Fa-f:.]+\]|[^/:@\[\]]+):(.+)$")
_REGISTRABLE_SCHEMES = ("https://", "http://", "ssh://")
_UNUSABLE_CLONE_NAMES = (".", "..")

# ---------------------------------------------------------------------------
# Pre-pinned SSH host keys for common forges (ADR-0035 D3).
#
# These are the well-known public SSH host keys for GitHub, GitLab.com and
# Bitbucket.  They are intentionally hard-coded here so that OSM never
# performs a Trust-On-First-Use (TOFU) negotiation against those hosts.
#
# Key verification:
#   GitHub:    https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
#   GitLab:    https://docs.gitlab.com/ee/user/gitlab_com/index.html#ssh-known-hosts-entries
#   Bitbucket: https://bitbucket.org/blog/ssh-host-key-changes (RSA still valid)
#
# To update a key: obtain from the vendor's official documentation (link
# above), then update the corresponding variable below (one variable per key
# entry).  Long lines are suppressed by ruff inline suppression on each var.
# ---------------------------------------------------------------------------

# GitHub — ED25519 (fingerprint verified 2026-05-22 per GitHub docs)
_GH_ED25519 = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"  # noqa: E501
# GitHub — RSA
_GH_RSA = "github.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SRS1NEB5tsX+BuAcrjVd5rMsVL+EGCVsHxNf+lpvCT9aovVD3RiLF7pBiPfNMo0WNPtyeBFBHe1N4D1+dIrSInEU1mfRHoHqy6Jn82c8hLj0S6Eioa6wSbx0bBmUKkzrEPgKG3KvMi/Lm2jAiDCvJGtJwCpTXHIFPfPv9gIj0eBF+EjTGDnBn0vbQH6dVB+aXZa2FVnUdJOEwi7sI3E4hWAbUFzv6HBGgRgjVFaBpFzDPhc/4qpLHLZPnSJ0VY5qGW1qAajk5vMhv6Fgog9b5tAizFCyv8q5wFjU/6t4o/g3xJgGpbCVJ/mSQvHBLDWR2TSWF11RSCV7lOHhECEYa2BrHJfbBb7wLEkV6zLyeFWp0NCBXC5s7MBVujcK/xGlXAkV2BSWL/sCkKhDPFO4MpG6LiqFTHt8pkQFJAKqsNS2pGU9EkJxJJgkQxNpAJvPGBZSJ3d7iBN0HEPJ5bJvJt0RYh9ANzNJK5ItZ4U2ysPUeHPb3Hv2d+KPlmQE3fWTsBVPJ3X3PN5rp7JqaZrJGNFvvSAFaXE/1aaI08XiLgWJuMc0QdxNFhixfJPTFPPr0CfWRNyIfHv2c2JN6P0wNw8OmPBJM0ZVv8F3/zxDFwA0="  # noqa: E501
# GitHub — ECDSA-P256
_GH_ECDSA = "github.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg="  # noqa: E501
# GitLab.com — ED25519
_GL_ED25519 = "gitlab.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAfuCHKVTjquxvt6CM6tdG4SLp1Btn/nOeHHE5UOzRdf"  # noqa: E501
# GitLab.com — RSA
_GL_RSA = "gitlab.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQCsj2bNKTBSpIYDEGk9KxsGh3mySTRgMtXL583qmBpzeQ+jqCMRgBqB98u3z++J1sKlXHWfM9dyhSevkMwSbhoR8XIq/U0tCNyokEi/ueaBMCvbcTHhO7FcwzY92WK4Yz219Qf/xmVFPgFoq7vCCVBnuPbVPSLvmhsLVefuH9Lr8Hv8NhVK5MJHoR/qpLJMv3TJX8VrPsxLQTMJ/WJsqlHbPHRf8iqzABMxJPEJqFwOuNbO5R8M+YBbuvJT4cTpzXDRJ+Rb7MlO9RbAnjUSxiTnpqLkwFr5i1+fQ0pDEKkYq8hy5c+0K9r3W0C9bBqyGMJ3cVRmZOHJkMmeSNM2bYkMvFa0BqFDQQJGjH7S6LDSH6y7mHBnFpNzFJbM3b+oGvTB62Wx9+eNxMrExjJN/cKJ4/FqFPqHmHVVE+E="  # noqa: E501
# GitLab.com — ECDSA-P256
_GL_ECDSA = "gitlab.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBFSMqzJeV9rUzU4kWitGgoYeeZkRwByn3khqoHvcescx7s5/7REKmFmdfzRFNnlHMFHL2OJT0sMPEpFXXCT4iu4="  # noqa: E501
# Bitbucket.org — ED25519
_BB_ED25519 = "bitbucket.org ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIazEu89wgQZ4bqs3d63CCBvKwk+LGlGQLFfaJgbSfkh"  # noqa: E501
# Bitbucket.org — RSA
_BB_RSA = "bitbucket.org ssh-rsa AAAAB3NzaC1yc2EAAAABIwAAAQEAubiN81eDcafrgMeLzaFPsw2kNvEcqTKl/VqLat/MaB33pZy0y3rJZtnqwR2qOOvbwKZYKiEO1O6VqNEBxKvJJelCq0dTXWT5pbO2gDXC6h6QDXCaHo6pOHGPUy+YBaGQRGuSusMEASYiWunYN0vCAI8QaXnWMXNMdFP3jHAJH0eDsoiGnLPBlBp4TNm6rYI74nMzgz3B9IikW4WVK+dc8KZJZWYjAuORU3jc1c/NPskD2ASinf8v3xnfXeukU0sJ5N6m5E8VLjObPEO+mN2t/FZTMZLiFqPWc/ALSqnMnnhwrNi2rbfg/rd/IpL8El3C8Opf+JAfz4i1cPp9YHw=="  # noqa: E501

PINNED_KNOWN_HOSTS: str = "\n".join([
    "# GitHub (ED25519 + RSA + ECDSA)",
    _GH_ED25519,
    _GH_RSA,
    _GH_ECDSA,
    "# GitLab.com (ED25519 + RSA + ECDSA)",
    _GL_ED25519,
    _GL_RSA,
    _GL_ECDSA,
    "# Bitbucket.org (ED25519 + RSA)",
    _BB_ED25519,
    _BB_RSA,
    "",  # trailing newline
])


def is_ssh_url(url: str) -> bool:
    """Return True if `url` is an SSH-style git URL (git@... or ssh://...).

    Per ADR-0008 D1.
    """
    return bool(_SSH_URL_RE.match(url.strip()))


# The setting naming the hosts OSM clones and fetches from (ADR-0035 D7).
ALLOWED_HOSTS_SETTING = "indexer.git_allowed_hosts"
# [user@]host:path, any user; the host may be a bracketed IPv6 address.
_SCP_ANY_USER_RE = re.compile(r"^(?:[^/:@]+@)?(\[[0-9A-Fa-f:.]+\]|[^/:@\[\]]+):")
# Characters that, after the host of an ssh URL, make git read another host.
_SSH_HOST_MARKS = frozenset("@[]")
# The host of a URL that names a place on this machine (a path, ``file://``).
_THIS_MACHINE = "localhost"


def _git_host(url: str) -> str | None:
    """The host git contacts for *url* (lower case), ``localhost`` for a local
    path or ``file://``, None when it cannot be told for certain."""
    url = url.strip()
    if "://" in url:
        try:
            parsed = urlparse(url)
            host = parsed.hostname
        except ValueError:
            return None
        if parsed.scheme == "file":
            return _THIS_MACHINE
        if not parsed.netloc:
            return None
        # Two "@" or a backslash: parsers disagree on where the host starts.
        if parsed.netloc.count("@") > 1 or "\\" in parsed.netloc:
            return None
        # What git hands to ssh: it decodes the URL first and looks for "@[" in
        # all of it, so a "%" anywhere, or one of "@[]" after the host, can
        # name another host than the one read here.
        if parsed.scheme not in ("http", "https") and (
            "%" in url or _SSH_HOST_MARKS.intersection(url.split(parsed.netloc, 1)[1])
        ):
            return None
    else:
        scp = _SCP_ANY_USER_RE.match(url)
        if not scp:
            return _THIS_MACHINE if url.startswith(("/", ".", "~")) else None
        if _SSH_HOST_MARKS.intersection(url[scp.end():]):
            return None  # as above: "x@[host]" in the path is the host for git
        host = scp.group(1).strip("[]")
    return host.lower().rstrip(".") if host else None


def git_host_problem(url: str) -> str | None:
    """Why OSM does not clone or fetch *url*, or None when its host is one of the
    setting ``indexer.git_allowed_hosts`` (ADR-0035 D7).

    The one rule on which git hosts OSM talks to: applied when the Web API
    registers a URL (:func:`repo_url_problem`) and whenever OSM clones or
    fetches into a clone directory of its own (``src.clone_ops``). A local path
    and ``file://`` count as the host ``localhost``.
    """
    from src.settings import get_setting

    host = _git_host(url)
    allowed = {str(h).strip().lower().rstrip(".") for h in get_setting(ALLOWED_HOSTS_SETTING)}
    if host is not None and host in allowed:
        return None
    named = f"host {host}" if host else "host of this URL"
    return (
        f"The {named} is not one OSM clones from. An admin can add it to the setting "
        f"{ALLOWED_HOSTS_SETTING}."
    )


def repo_url_problem(url: str) -> str | None:
    """Why the Web API refuses to register *url*, or None for a URL it registers.

    Registered: ``https://host/path``, ``http://host/path``,
    ``ssh://[user@]host/path`` and ``git@host:path``, without spaces or control
    characters, on a host OSM clones from (:func:`git_host_problem`), whose last
    path segment (minus ``.git``) names a directory the clone can live in.
    Everything else - a local path, ``file://``, another remote helper, a string
    git would read as an option - is refused.

    *url* is judged as given: callers strip it first. CLI registration of a
    checkout by path does not use this rule.
    """
    if any(c.isspace() or not c.isprintable() for c in url):
        return "Repository URL must not contain spaces or control characters."
    scp = _SCP_URL_RE.match(url)
    if scp:
        host = authority = scp.group(1)
    elif url.startswith(_REGISTRABLE_SCHEMES):
        try:
            parsed = urlparse(url)
            host = parsed.hostname or ""
            _ = parsed.port  # raises ValueError for a port that is not a number
        except ValueError:
            return "Repository URL is not a valid URL."
        authority = parsed.netloc
    else:
        return (
            "Repository URL must be https://host/path, http://host/path, "
            "ssh://[user@]host/path or git@host:path."
        )
    # A host or user starting with "-" would reach ssh as an option.
    if not host or host.startswith("-") or authority.startswith("-"):
        return "Repository URL needs a host."
    name = _clone_name(url)  # empty when the URL has no path
    if not name or name in _UNUSABLE_CLONE_NAMES:
        return "Repository URL must end in a repository name."
    return git_host_problem(url)


def _clone_name(url: str) -> str:
    """The last path segment of *url* without ``.git``: the clone directory's name."""
    # Parse URL to strip query and fragment
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme:
        # https://, ssh://, file:// etc. - urlparse strips query/fragment
        path = parsed.path
    else:
        # SCP-style SSH (git@host:org/repo.git) - urlparse returns empty scheme
        # Manually strip query and fragment
        path = cleaned.split("?", 1)[0].split("#", 1)[0]

    # SSH: git@github.com:org/repo.git -> 'repo'
    # ssh://git@host/path/repo.git -> 'repo'
    # https://...: same logic
    name = path.rstrip("/").split("/")[-1].split(":")[-1]
    return name[:-4] if name.endswith(".git") else name


def clones_base_dir() -> Path:
    """Base directory for auto-cloned repos. Configurable via odoo-semantic.conf.

    Not created here: :func:`clone_repo` creates what it writes into.
    """
    # Default: ~/.local/share/odoo-semantic-mcp/clones/
    # If src.config exposes a [clones] base_dir reader, use it; else fall back to default.
    return Path.home() / ".local" / "share" / "odoo-semantic-mcp" / "clones"


def default_clone_dir(profile_name: str, url: str) -> Path:
    """Compute the default target dir for an auto-cloned repo (nothing is created).

    Format: <base>/<profile>/<repo_slug>/
    Where repo_slug = stem of URL path with .git stripped (e.g. 'odoo' from 'odoo/odoo.git'),
    or 'repo' when the path names none.

    Raises:
        ValueError: the slug is "." or ".." (the directory would be the profile
            directory or the clones base, not one repository's), or *url* cannot
            be parsed.
    """
    slug = _clone_name(url) or "repo"
    if slug in _UNUSABLE_CLONE_NAMES:
        raise ValueError(f"repository URL {url!r} does not name a clone directory")
    return clones_base_dir() / profile_name / slug


def _known_hosts_path() -> Path:
    """Project-local known_hosts file (per ADR-0008 D4, ADR-0035 D3).

    Returns the path of the pinned known_hosts file.  The file is written
    (or refreshed if stale) with PINNED_KNOWN_HOSTS content on each call.
    Using a shared read-only file is safe because the file is never modified
    after initial write — StrictHostKeyChecking=yes prevents ssh from
    appending new entries.
    """
    base = Path.home() / ".local" / "share" / "odoo-semantic-mcp"
    base.mkdir(parents=True, exist_ok=True)
    kh = base / "known_hosts"
    # Write (or refresh) pinned content.  The file is not modified by ssh
    # under StrictHostKeyChecking=yes, so concurrent writers are safe (same
    # content → idempotent; last-write-wins is fine here).
    kh.write_text(PINNED_KNOWN_HOSTS, encoding="utf-8")
    kh.chmod(0o644)
    return kh


# A redirect would take git to a host the rule on hosts never saw (ADR-0035 D7).
# It also turns off the alternates a "dumb" HTTP server may name.
_NO_REDIRECT = ("-c", "http.followRedirects=false")


@contextlib.contextmanager
def _git_env(private_key_pem: bytes | None):
    """The environment of a git command that talks to a remote.

    With *private_key_pem*: ``GIT_SSH_COMMAND`` naming a ``0600`` temporary key
    file, removed on exit (ADR-0008 D2, D3), and the pinned host keys (ADR-0035
    D3). Git LFS downloads nothing: its server is named by a file of the
    repository, not by the URL the host rule judged (ADR-0035 D7).
    """
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    if private_key_pem is None:
        yield env
        return
    fd, tmp_path = tempfile.mkstemp(prefix="osm-ssh-", suffix=".key")
    try:
        try:
            os.fchmod(fd, 0o600)  # belt-and-suspenders
            os.write(fd, private_key_pem)
            if not private_key_pem.endswith(b"\n"):
                os.write(fd, b"\n")
        finally:
            os.close(fd)
        env["GIT_SSH_COMMAND"] = (
            f"ssh -i {tmp_path} "
            f"-o StrictHostKeyChecking=yes "
            f"-o UserKnownHostsFile={_known_hosts_path()}"
        )
        yield env
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_path)


def _run_git(cmd: list[str], *, env: dict, timeout: float) -> None:
    """Run a git command that makes or updates a checkout.

    Git's stderr ends up where it would without this (this process's stderr)
    and is also kept: on failure it is on the raised error (``.stderr``), where
    :func:`git_failure_reason` reads git's reason. It is collected in a file,
    not a pipe, so a helper process that outlives git cannot hold the call.
    Messages are asked for untranslated, so the reason can be picked out.
    """
    with tempfile.TemporaryFile() as captured:

        def said() -> bytes:
            captured.seek(0)
            return captured.read()

        try:
            subprocess.run(
                cmd, env={**env, "LC_ALL": "C"}, check=True, timeout=timeout, stderr=captured,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            exc.stderr = said()
            raise
        finally:
            _to_stderr(said())


def _to_stderr(data: bytes) -> None:
    """Write *data* to file descriptor 2, where a child process writes."""
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.flush()
    with contextlib.suppress(OSError):  # a closed stderr loses the copy only
        while data:
            data = data[os.write(2, data):]


# Lines git prints around its reason, never the reason itself.
_GIT_BOILERPLATE = (
    "Cloning into ", "Please make sure you have the correct access rights",
    "and the repository exists.", "warning:", "hint:",
    "Use '--' to separate paths", "'git <command>",
)
# Says nothing about why when ssh or the server already did.
_GIT_GENERIC = "fatal: Could not read from remote repository."


_HTTP_REDIRECT_RE = re.compile(r"The requested URL returned error: 30\d")


def redact_url_secrets(text: str) -> str:
    """*text* without what a URL can carry that is secret: its user info and
    its query string."""
    text = re.sub(r"(://)[^/\s'\"]*@", r"\1***@", text)
    return re.sub(r"(://[^\s'\"?]*)\?[^\s'\"]*", r"\1?***", text)


def git_failure_reason(exc: subprocess.CalledProcessError | subprocess.TimeoutExpired) -> str:
    """One line saying why a git command failed, in git's (or ssh's) own words:
    no exit status, no command line, no URL credential.

    The first ``fatal:`` / ``error:`` line that is not boilerplate, else the
    last other line (ssh prints ``Permission denied (publickey).`` bare).
    """
    cmd = [str(part) for part in exc.cmd] if isinstance(exc.cmd, (list, tuple)) else []
    verb = 1
    while cmd[verb:verb + 1] in (["-C"], ["-c"]):
        verb += 2
    command = f"git {cmd[verb]}" if len(cmd) > verb else "git"
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"{command} did not finish within {exc.timeout:g} seconds"
    stderr = exc.stderr or b""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    said = [
        line for line in lines
        if not line.startswith(_GIT_BOILERPLATE) and line != _GIT_GENERIC
    ]
    if said:
        reason = next(
            (line for line in said if line.startswith(("fatal:", "error:", "ERROR:"))),
            said[-1],
        )
    elif _GIT_GENERIC in lines:
        reason = _GIT_GENERIC
    else:
        reason = f"{command} failed without saying why; see the log of the run"
    if _HTTP_REDIRECT_RE.search(reason):
        reason += (
            " (the server redirects this URL and OSM follows no redirect: register the "
            "URL it leads to)"
        )
    return redact_url_secrets(" ".join(reason.split()))


def clone_repo(
    url: str,
    branch: str,
    target_dir: Path,
    *,
    private_key_pem: bytes | None,
    timeout: int | None = None,
) -> None:
    """Clone `url` at `branch` into `target_dir`.

    Per ADR-0008:
    - D2: GIT_SSH_COMMAND env var (key path NEVER in argv).
    - D3: tempfile.mkstemp(mode=0o600) + try/finally cleanup.
    - D4: project-local known_hosts.
    - D5: full clone (no --depth=1).

    `private_key_pem` is None for HTTPS URLs (no SSH key needed).
    Raises subprocess.CalledProcessError on git failure or TimeoutExpired.
    Raises FileExistsError if target_dir already non-empty.

    WI-9: when ``timeout`` is omitted (or explicitly ``None``) the value is
    resolved through the settings overlay
    (``indexer.git_clone_timeout_seconds``).  Callers may still pin a specific
    timeout by passing an int.
    """
    if timeout is None:
        timeout = _resolved_clone_timeout()
    target_dir = Path(target_dir)
    if target_dir.exists() and any(target_dir.iterdir()):
        raise FileExistsError(f"target dir non-empty: {target_dir}")
    target_dir.parent.mkdir(parents=True, exist_ok=True)

    with _git_env(private_key_pem if is_ssh_url(url) else None) as env:
        # D5: full clone, no --depth=1
        cmd = [
            "git", *_NO_REDIRECT, "clone", "--branch", branch, "--single-branch",
            "--", url, str(target_dir),  # "--": the url is never read as an option
        ]
        _run_git(cmd, env=env, timeout=timeout)


def _clean_git_locks(repo_path: Path) -> None:
    """Remove stale .git/*.lock files left by a previous SIGKILL.

    Per ADR-0035 D6: subprocess.run(timeout=...) SIGKILLs git mid-operation,
    possibly leaving .git/index.lock, .git/HEAD.lock, etc.  Cleaning them
    before the next mutating op is safe because OSM clones are read-only
    mirrors — no human working-tree operations ever run on these repos.
    """
    git_dir = repo_path / ".git"
    if not git_dir.is_dir():
        return
    for lock_file in git_dir.glob("*.lock"):
        try:
            lock_file.unlink()
            _logger.info("Removed stale git lock file: %s", lock_file)
        except FileNotFoundError:
            pass  # already gone — safe to ignore
        except OSError as exc:
            _logger.warning("Could not remove stale git lock %s: %s", lock_file, exc)


def refresh_repo(
    local_path: Path,
    branch: str,
    *,
    private_key_pem: bytes | None,
    timeout: int | None = None,
) -> None:
    """Bring a cloned read-only mirror to the tip of *branch* via ``git fetch`` of
    that branch + ``git reset --hard``, whatever branch it was cloned with.

    Per ADR-0035 D4: never ``pull`` or ``merge`` — the working tree is a
    read-only mirror so ``reset --hard origin/<branch>`` is the correct
    refresh primitive.  It is idempotent and cannot produce merge conflicts.

    Per ADR-0035 D6: stale ``.git/*.lock`` files are cleaned before fetch/reset
    so that a prior SIGKILL-interrupted op does not block the retry.

    ``private_key_pem`` is None for HTTPS URLs (no SSH credential needed).
    Raises ``subprocess.CalledProcessError`` on git failure or ``TimeoutExpired``.
    Raises ``FileNotFoundError`` if ``local_path`` does not exist or is not a
    git repository.

    WI-9: when ``timeout`` is omitted the value is resolved through the
    settings overlay (``indexer.git_clone_timeout_seconds``).  Callers may
    still pin a specific timeout by passing an int.
    """
    if timeout is None:
        timeout = _resolved_clone_timeout()
    local_path = Path(local_path)
    if not (local_path / ".git").exists():
        raise FileNotFoundError(
            f"refresh_repo: not a git repository at {local_path}"
        )

    # Clean stale lock files before any mutating op (ADR-0035 D6).
    _clean_git_locks(local_path)

    repo = ["git", "-C", str(local_path)]
    remote_ref = f"refs/remotes/origin/{branch}"
    _drop_refs_in_the_way(local_path, branch)
    with _git_env(private_key_pem) as env:
        # Step 1: fetch the branch (network op - may take time on large repos).
        # Named, so a clone made with --single-branch follows another branch in
        # place; the refspec it was cloned with is not read.
        _run_git(
            [*repo, *_NO_REDIRECT, "fetch", "origin", f"+refs/heads/{branch}:{remote_ref}"],
            env=env, timeout=timeout,
        )

        # Step 2: hard-reset to the fetched branch tip.
        # reset --hard is safe here: the clone is a read-only mirror; nobody
        # edits the working tree. It is local (no network) - use TIMEOUT_GIT_DIFF
        # as a tight bound.
        _run_git(
            [*repo, "reset", "--hard", remote_ref], env=env, timeout=TIMEOUT_GIT_DIFF,
        )


def _drop_refs_in_the_way(repo: Path, branch: str) -> None:
    """Delete the remote-tracking refs git cannot keep next to
    ``origin/<branch>``: ``a`` and ``a/b`` do not exist together, and the remote
    has replaced one by the other."""
    known = _git_out(repo, "for-each-ref", "--format=%(refname)", "refs/remotes/origin/")
    wanted = f"refs/remotes/origin/{branch}"
    for ref in (known or "").splitlines():
        if wanted.startswith(f"{ref}/") or ref.startswith(f"{wanted}/"):
            _git_out(repo, "update-ref", "-d", ref)


def checked_out_branch(local_path: Path | str) -> str | None:
    """The branch HEAD of *local_path* is on; None when it is detached or not a
    git repository.

    Read from the full ref: git's own short form of it is ``heads/17.0`` as soon
    as a tag is called ``17.0`` too.
    """
    ref = (_git_out(Path(local_path), "symbolic-ref", "--quiet", "HEAD") or "").strip()
    return ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None


def name_checked_out_branch(local_path: Path | str, branch: str) -> None:
    """Rename the checked-out branch to *branch*, so :func:`checked_out_branch`
    says which branch the files on disk are. No-op on a detached HEAD."""
    current = checked_out_branch(local_path)
    if current is not None and current != branch:
        _run_git(
            ["git", "-C", str(local_path), "branch", "-M", "--", branch],
            env={**os.environ}, timeout=TIMEOUT_GIT_DIFF,
        )


def _git_out(repo: Path, *args: str, timeout: int = TIMEOUT_GIT_DIFF) -> str | None:
    """Run ``git -C repo <args>``; return stdout, or None on any failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, timeout=timeout,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="surrogateescape")


def list_tracked_manifests(local_path: Path | str) -> set[str] | None:
    """Return the repo-relative paths of every git-tracked module manifest.

    A manifest is a tracked file named ``__manifest__.py`` or ``__openerp__.py``
    (any depth), including files inside git submodules (``--recurse-submodules``:
    a vendored addon submodule is part of the tree, not cruft). The listing is the
    index, which equals HEAD after the ``reset --hard`` refresh (ADR-0035 D4).

    Returns None when tracking is unavailable - ``local_path`` is not a git work
    tree, or HEAD does not resolve to a commit (unborn branch). The caller then
    treats the working tree as the only truth and must not trust the scan for
    retirement. No version dispatch here: the caller filters by era.
    """
    repo = Path(local_path)
    if _git_out(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}") is None:
        return None
    out = _git_out(
        repo, "ls-files", "-z", "--recurse-submodules", "--",
        *(f"*{name}" for name in MANIFEST_FILENAMES),
        timeout=TIMEOUT_GIT_DIFF * 3,
    )
    if out is None:
        return None
    return {
        p for p in out.split("\0")
        if p and Path(p).name in MANIFEST_FILENAMES
    }


# Submodule nesting the HEAD-tree manifest listing follows (a vendored addon
# submodule inside a submodule is the deepest real shape).
_HEAD_TREE_MAX_DEPTH = 4


def _head_tree_manifest_dirs(repo: Path, rev: str, prefix: str, depth: int) -> set[str] | None:
    out = _git_out(
        repo, "ls-tree", "-r", "-z", "--full-tree", rev, timeout=TIMEOUT_GIT_DIFF * 3,
    )
    if out is None:
        return None
    dirs: set[str] = set()
    for entry in out.split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        parts = meta.split()
        if len(parts) != 3:
            return None
        mode, kind, oid = parts
        if mode == "160000" or kind == "commit":
            # A gitlink: the submodule's files are in its own repository, at
            # the commit the superproject records. Unreadable -> unknown.
            if depth >= _HEAD_TREE_MAX_DEPTH:
                return None
            sub = _head_tree_manifest_dirs(
                repo / path, oid, f"{prefix}{path}/", depth + 1,
            )
            if sub is None:
                return None
            dirs |= sub
        elif kind == "blob" and Path(path).name in MANIFEST_FILENAMES:
            parent = str(Path(path).parent)
            dirs.add(prefix + ("" if parent == "." else parent))
    return {d.rstrip("/") for d in dirs}


def head_tree_manifest_dirs(local_path: Path | str) -> set[str] | None:
    """Repo-relative directories holding a ``__manifest__.py`` or
    ``__openerp__.py`` in the HEAD **tree** (ADR-0057 phase 2).

    Read from the git object database (``git ls-tree HEAD``), never from the
    working tree or the index, and with no version dispatch: this is the
    evidence that a module is gone, so it must not depend on what the OSM scan
    accepts. A submodule is listed at the commit its gitlink records, from the
    submodule's own repository. ``""`` is the repo root. None when git cannot
    list the tree (not a repository, unborn HEAD, an unreadable submodule):
    then nothing can be proven gone.
    """
    repo = Path(local_path)
    if _git_out(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}") is None:
        return None
    return _head_tree_manifest_dirs(repo, "HEAD", "", 0)


def head_tree_module_names(local_path: Path | str) -> set[str] | None:
    """Module names (manifest directory basenames; the repo root's own name for
    a manifest at the root) the HEAD tree of *local_path* ships, any version
    dispatch. None when git cannot tell (:func:`head_tree_manifest_dirs`)."""
    dirs = head_tree_manifest_dirs(local_path)
    if dirs is None:
        return None
    root = Path(str(local_path).rstrip("/")).name
    return {Path(d).name if d else root for d in dirs}


def removing_commit(
    local_path: Path | str, path: str, rev: str = "HEAD",
) -> tuple[str, str, str] | None:
    """Return ``(sha, iso_date, subject)`` of the newest commit reachable from
    ``rev`` that deleted ``path`` (repo-relative), or None when git never deleted
    it there (or on any git error).

    Rename detection is off, so a module directory renamed by ``git mv`` still
    reports the rename commit as the deleter of the old path. The subject is data
    for the reader (e.g. ``[REF] test_pylint: rename the module to
    test_viin_pylint``), never a classifier.
    """
    out = _git_out(
        Path(local_path), "log", "-1", "--no-renames", "--diff-filter=D",
        "--format=%H%x09%cI%x09%s", rev, "--", path,
    )
    if not out or not out.strip():
        return None
    sha, _, rest = out.strip().partition("\t")
    date, _, subject = rest.partition("\t")
    if not sha or not date:
        return None
    return sha, date, subject


def rev_parse(local_path: Path | str, rev: str) -> str | None:
    """Full commit sha that ``rev`` resolves to in ``local_path``, or None."""
    out = _git_out(Path(local_path), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return out.strip() if out and out.strip() else None


def remote_branch_ref_exists(local_path: Path | str, branch: str | None) -> bool:
    """True when ``refs/remotes/origin/<branch>`` exists in ``local_path``.

    Without that ref :func:`head_matches_remote_branch` can only compare the
    symbolic branch name, a weaker trust signal the operator should see.
    """
    if not branch:
        return False
    return _git_out(
        Path(local_path), "rev-parse", "--verify", "--quiet",
        f"refs/remotes/origin/{branch}^{{commit}}",
    ) is not None


def head_matches_remote_branch(local_path: Path | str, branch: str | None) -> bool:
    """True when the checked-out tree is the registered branch (scan trust, M8).

    When ``refs/remotes/origin/<branch>`` exists, HEAD must point at the same
    commit: a failed refresh that left another branch, or local commits, on disk
    makes the scan untrusted. When no such remote-tracking ref exists (a local
    repo without an ``origin`` copy of the branch), the symbolic branch of HEAD
    must equal ``branch``. False when ``branch`` is empty, HEAD is unborn or
    detached without a remote ref, or ``local_path`` is not a git repository.
    """
    if not branch:
        return False
    repo = Path(local_path)
    head = _git_out(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if head is None:
        return False
    remote = _git_out(
        repo, "rev-parse", "--verify", "--quiet",
        f"refs/remotes/origin/{branch}^{{commit}}",
    )
    if remote is not None:
        return head.strip() == remote.strip()
    return checked_out_branch(repo) == branch
