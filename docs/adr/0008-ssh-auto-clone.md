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
row would hold the per-repo git locks while that run starts, and the run skips a locked
repo.

For the same reason no Web UI index start (repo, profile, index-all, reset-embed) is
accepted while a clone or fetch holds the git lock of a repository it would index (HTTP
409). The lock is read from `pg_locks`, not from `clone_status`: a cloner that died leaves
`pending` behind and holds nothing.

Whether a row has a checkout, and whether OSM makes one, has one answer:
`clone_ops.checkout_state(local_path, clone_status)`, read from the disk by the index run,
clone-all, `clone-profile`, the lifecycle audit and the repo listing (field `checkout`,
which adds `cloning` while the repo's git lock is held):

- `present` - a directory is at `local_path`;
- `missing` - none, and the next index run or clone-all clones it: `local_path` is inside the
  clones base (under any profile name) or empty, and `clone_status` is not `cloned`;
- `unavailable` - none, and OSM does not clone it by itself: a `cloned` checkout that vanished
  (a missing mount must not be replaced), or a path registered by hand that is not there.
  `python -m src.cloner --repo-id N` clones it on demand.

`clone_status` records how the last clone ended; it does not say what is on disk.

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

Computing a clone path creates nothing. In the clones base an empty directory, or the leftover
of a killed clone (a lone `.git` with no commit, which has no fetch refspec and cannot be
refreshed), is not a checkout; the next clone removes it under the repo and directory locks.

A profile holds one repository per clone directory: two repos on one checkout would index
and reset each other. `RepoStore.add_repo` and `update_repo` (URL change) refuse the
second one (`CloneDirConflictError`, HTTP 409) with the profile row locked, whether the
directory is the other repo's `local_path` or where the cloner would put it.

### D9 - What the Web API registers

The add, batch add and edit endpoints accept one rule, `git_utils.repo_url_problem`:
`https://host/path`, `http://host/path`, `ssh://[user@]host/path` or `git@host:path`,
without spaces or control characters, with a host, a path and a repository name. A local
path, `file://` or a string git would read as an option is refused, for admins too.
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
