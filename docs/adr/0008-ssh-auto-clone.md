# ADR-0008 — SSH Auto-Clone (M6 Wave 4)

**Status:** Accepted (2026-05-11)

**Context:** M5 shipped FERNET-encrypted `ssh_key_pairs` table + Web UI to generate/list/delete Ed25519 keypairs (ADR-0004). Admins still cannot register a repo without manually cloning and passing `--local-path` to `add-repo`. M6 Wave 2 (ADR-0007) requires full git history for the incremental indexer (`git diff old..new`). M6 Wave 4 closes the loop: detect SSH URL → auto-clone via stored key → set `local_path` automatically.

## Decisions

### D1 — URL detection: regex `^git@|^ssh://`

SSH URLs match either:
- `git@host:path/to/repo.git` (GitHub SSH shorthand)
- `ssh://git@host/path/to/repo.git` (explicit SSH URI)

HTTPS URLs (`https://...`) continue the current manual flow (out of scope: HTTPS basic-auth tokens).

### D2 — Key delivery via `GIT_SSH_COMMAND` env var, NOT `-i` flag

The private key path is passed to `git clone` via environment variable, never as a command-line argument:

```bash
GIT_SSH_COMMAND="ssh -i <tmp_key> -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=<project_known_hosts>" \
  git clone --branch <branch> --single-branch <url> <target>
```

**Rationale:** `/proc/<pid>/cmdline` is world-readable on most Linux systems. Passing key path via `-i` flag leaves a trace. Environment variables are private to the process (readable only via `/proc/<pid>/environ` which requires process ownership or root). Further, `GIT_SSH_COMMAND` is standard Git convention (preferred over `-c core.sshCommand`).

### D3 — Tempfile atomic creation + cleanup invariant

Key decryption stores the plaintext in a secure tempfile:

```python
fd, tmp_key = tempfile.mkstemp(prefix='osm-ssh-', suffix='.key')
try:
    os.fchmod(fd, 0o600)  # belt-and-suspenders
    os.write(fd, decrypted_key_bytes)
    if not decrypted_key_bytes.endswith(b"\n"):
        os.write(fd, b"\n")
finally:
    os.close(fd)
# clone via GIT_SSH_COMMAND pointing to tmp_key
```

**Mode 0o600:** set via `fchmod()` after create, ensures secure permissions before key is written.    
**try/finally:** cleanup runs on success, failure, and mid-clone exception (e.g., network error, auth failure).  
**SIGKILL leak:** if orchestrator kills the process mid-finally, tempfile remains. Accepted trade-off (best-effort; system tmpdir cleanup on reboot handles it).

### D4 — Project-local `known_hosts`, NOT system `~/.ssh/known_hosts`

Host key verification writes to:

```
~/.local/share/odoo-semantic-mcp/known_hosts
```

**Rationale:**
- Multi-tenant safe (no shared system state between projects/deployments).
- NEVER touches system `~/.ssh/known_hosts` (non-portable; conflicts with user's personal SSH setup).
- Admin can manually inspect/clear if MITM suspected: `cat ~/.local/share/odoo-semantic-mcp/known_hosts`.

**Policy:** `-o StrictHostKeyChecking=accept-new` persists fingerprints. No interactive prompt; safe for background indexing.

### D5 — Full clone (NOT `--depth=1`)

Clone command: `git clone --branch <branch> --single-branch <url> <target>`

No `--depth=1` shallow clone. **Rationale:** ADR-0007 incremental indexer (M6 Wave 2) requires full git history to compute `git diff old..new` between commits. Shallow clone would force full reindex on every change (defeating incremental benefit). Trade-off: large Odoo repos take 3–10 minutes to clone. Handled via background job pattern (D6).

### D6 — Background clone via subprocess + `clone_status` lifecycle

Mirror M5.5 `indexer_jobs` pattern. Web UI `POST /repos/repos` form submission spawns async cloner:

```
User action: POST /repos/repos (with ssh_key_id=<N>)
↓
Web UI redirects to /repos (returns status=303)
↓
Spawn subprocess: python -m src.cloner --repo-id N
↓
Cloner fetches key, spawns git, updates repos.clone_status ← "cloned" or "error"
↓
Web UI polls GET /repos/repos/{id}/clone-status every 5s (JSON endpoint)
```

Cloner process:
1. Read repo + SSH key from DB.
2. Decrypt key (FERNET).
3. Spawn `git clone` with `GIT_SSH_COMMAND`.
4. On success/failure, update `repos.clone_status` + optional `repos.clone_error_msg`.
5. Exit.

The batch add (`POST /api/repos/profiles/{id}/repos`) spawns no cloner. Its rows are
`clone_status='manual'` at the managed clone directory (D8), and the profile's next index
run clones them (`pipeline_repo._ensure_repo_checkout`), one per run worker. A cloner per
row would hold the per-repo git locks that run then waits for.

An index run that finds a repository's git lock held waits for it, as long as one git command
may run (setting `indexer.git_clone_timeout_seconds`), and then indexes the repository. When
the wait runs out the repository is reported as not indexed (`unavailable_repos`, exit 3).

So that a run does not start by waiting, no Web UI index start (repo, profile, index-all, reset-embed) is
accepted while a clone or fetch holds the git lock of a repository it would index (HTTP
409). The lock is read from `pg_locks`, not from `clone_status`: a cloner that died leaves
`pending` behind and holds nothing. (A cloner that has not taken its lock yet is not seen;
the run's own wait covers it.)

Whether a row has a checkout, and whether OSM makes one, has one answer:
`clone_ops.checkout_state` of the `repos` row, read by the index run, clone-all,
`clone-profile`, the lifecycle audit and reconcile, and the repo listing (field `checkout`,
which adds `cloning` while the repo's git lock is held):

- `present` - there is one: a directory registered by path, or, in the clones base, a clone of
  the URL the row has now in the directory the row records as its own (below);
- `missing` - none, and the next index run or clone-all clones it: `local_path` is inside the
  clones base (under any profile name) or empty, and the row does not record the directory as
  its own, or the clone there is of another URL (the row was edited);
- `unavailable` - none, and OSM does not clone it by itself: a `cloned` checkout that vanished
  (a missing mount must not be replaced), or a path registered by hand that is not there.
  `python -m src.cloner --repo-id N` clones it on demand.

**Whose directory it is.** `local_path` alone proves nothing: a registration writes the
directory the clone will go to, and under a freed profile name one may be there that was cloned
with another repository's key. A row records the directory as its own once it has used it: its
clone finished there (`clone_status` `cloned`) or it was indexed from there (`last_indexed_at`).
The second holds whatever the last attempt left in `clone_status`, so a checkout in use is never
given up because a fetch failed. When two rows record one directory it belongs to the one
registered first.

**Making a clone.** git clones into `<repo id>:cloning` next to the clone directory (no
repository can have a `:` in its directory name), and the finished clone is moved into place, so
a clone directory never holds half a clone. What was there is moved aside (`<repo id>:replaced`)
and deleted after the move: the clone of a URL the row no longer has, or a directory no row
records. A clone that fails changes nothing on disk. The disk needs room for a second copy of
that one repository meanwhile. What a killed clone left is deleted by the repository's next clone
or fetch, under its lock. A directory another row records is never touched: the clone is refused
with one line. Only plain directories of the clones base are ever replaced; a symlink or a
checkout registered by path never is. `apply-preset` registers a path inside the clones base as
`cloned`.

**After an edit.** Another URL is another clone: the next index run (or clone-all) makes it, at
the directory the new URL names; once it is there and recorded, the directory the row recorded
before under another name is deleted, unless another row records it. Another
branch is fetched into the clone by the next index run (ADR-0035 D4); until a fetch of it
succeeds the repository is reported unavailable, because what is on disk is the previous
branch.

The next index is a full one. The edit clears `repos.head_sha`, and so does whoever brings
another URL or branch into the checkout (index run or cloner) of a row whose `head_sha` was still
set. Only an index run that succeeded for the URL and branch the row has at that moment writes it
again and marks the row indexed, so failed runs, a switch made by the cloner or an edit during a run cannot turn it into an
incremental one. Cloning a vanished checkout of an unedited row again keeps `head_sha`.

Whoever clones or fetches a repo (spawned cloner, index run, command line) reports a failure
the same way: `clone_ops.failure_reason` is one line in git's or ssh's own words (no exit
status, no command line, no URL credential), recorded in `clone_error_msg` (clone) or
`lifecycle_attention` (pre-scan fetch). The repo's clone log
(`<job log dir>/osm-clone-<repo id>.log`) holds the latest clone or fetch: a spawned cloner
writes into it, and `clone_ops.record_attempt` writes it for the others, so a row never
shows an older attempt's log. Git's full stderr still reaches the running process's log.

### D7 — Schema delta: two new columns per ADR-0001 M6 policy

```sql
ALTER TABLE IF NOT EXISTS repos ADD COLUMN ssh_key_id INTEGER REFERENCES ssh_key_pairs(id) ON DELETE SET NULL;
ALTER TABLE IF NOT EXISTS repos ADD COLUMN clone_status TEXT NOT NULL DEFAULT 'manual';
```

Idempotent `ALTER TABLE IF NOT EXISTS` per ADR-0001. Existing rows: `clone_status='manual'` (legacy behavior preserved). New rows are `'manual'` until the cloner or the next index run clones them.

Distinct columns prevent overwrite collision:
- `repos.error_msg` — written exclusively by `update_repo_status` (indexer)
- `repos.clone_error_msg` — written exclusively by `set_clone_status` (cloner)

Keeping them separate ensures a cloner success path (`set_clone_status('cloned', error_msg=None)`) never clears a prior indexer error stored in `error_msg`, and vice versa. Implemented in M6 W4 Opus review fixup.

### D8 — Default clone target dir configurable

Clones land at:

```
~/.local/share/odoo-semantic-mcp/clones/<profile>/<repo_slug>/
```

Configurable via `[clones] base_dir` in `odoo-semantic.conf`. Prevents nested repo clones and centralizes management.

`<repo_slug>` is the last path segment of the URL without `.git`. A slug of `.` or `..`
is refused (`default_clone_dir` raises), so every clone directory lies inside its
profile's directory.

Computing a clone path creates nothing. A finished clone replaces what is in its directory (D6).

A profile holds one repository per clone directory: two repos on one checkout would index
and reset each other. `RepoStore.add_repo` and `update_repo` (URL change) refuse the
second one (`CloneDirConflictError`, HTTP 409) with the profile row locked, whether the
directory is the other repo's `local_path` or where the cloner would put it.

### D9 - What the Web API registers

The add, batch add and edit endpoints accept one rule, `git_utils.repo_url_problem`:
`https://host/path`, `http://host/path`, `ssh://[user@]host/path` or `git@host:path`,
without spaces or control characters, with a path, a repository name and a host OSM clones
from (setting `indexer.git_allowed_hosts`, ADR-0035 D7). An edit that keeps the stored URL is
not judged again. A local path, `file://` or a string git would read as an option is refused, for admins too.
`git clone` receives the URL after `--`. CLI commands that register a checkout by path
are not subject to this rule.

## Consequences

**Positive:**
- Admins paste SSH URL into Web UI → repo auto-cloned without leaving UI.
- Multi-tenant deploys safe (no shared `~/.ssh/`).
- Clone status badge surfaces failures in UI with error message.
- Full git history enables incremental indexing (ADR-0007).

**Negative:**
- Clone time visible in UI (minutes on large repos). Users may perceive slowness; mitigated by progress indicator.
- Extra table columns (D7) + subprocess overhead (D6). Negligible compared to indexing time.

**Risk:**
- Ed25519 key leaked if tempfile not cleaned up on SIGKILL (D3). Accepted: best-effort, system tmpdir cleans on reboot.
- `StrictHostKeyChecking=accept-new` auto-accepts first SSH key (D4). Suitable for CI/automation; admin should verify first fingerprint manually if security-sensitive.

## Out of scope (deferred to M7 or later)

- HTTPS basic-auth tokens in URL (security concerns; unclear use case).
- Per-host key binding (multi-host orgs may need it; complex).
- Host fingerprint UI review-before-accept (currently auto-accept + manual `known_hosts` edit).
- SSH key rotation script (defer to M5.5 pattern).

## Alternatives considered

1. **Pass key via `-i` flag** — leaks key path in `/proc/<pid>/cmdline`. Rejected.
2. **Use system `~/.ssh/known_hosts`** — not multi-tenant safe. Rejected.
3. **Shallow clone (`--depth=1`)** — breaks incremental indexer (ADR-0007). Rejected.
4. **Synchronous clone (block Web UI)** — poor UX for 3–10 minute operations. Rejected (D6 async better).

## References

- ADR-0001: Schema evolution policy (M6 idempotent ALTER)
- ADR-0004: FERNET encryption + ssh_key_pairs table (M5)
- ADR-0007: Incremental indexer (M6 Wave 2; requires full git history)
