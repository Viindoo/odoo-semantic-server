# Timeout & Performance Knobs

All timeout/batch constants are env-configurable. Set them in your `.env` or systemd `EnvironmentFile`.

## Why this matters

Odoo v17 alone has 605 modules and ~46k embeddings. v19+ is 30–50% larger. A full reindex of v8→v19 across all profiles takes many hours. Insufficient timeouts kill the run silently and lose progress.

**Boil-the-lake principle:** it's cheaper to set safe defaults now than discover a 4h reindex was killed at the 2h mark.

---

## Constants Reference

All defaults are defined in `src/constants.py` and read via `os.getenv()`.

### Git operations

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `TIMEOUT_GIT_CLONE` | 3600s | 600s | `src/constants.py` | odoo/odoo v17+ has 1M+ commits; SSH clone on slow link takes 30+ min. 600s reliably kills it. The setting `indexer.git_clone_timeout_seconds` overrides it. An index run also waits this long for another git operation on the same repository before it reports the repository as not indexed (exit 3). |
| `TIMEOUT_GIT_DIFF` | 30s | 10s | `src/constants.py` | git diff on a 600-module repo with slow NFS/network disk can exceed 10s. |
| `TIMEOUT_GIT_SCAN` | 30s | 10s | `src/constants.py` | git rev-parse HEAD during scan; raised symmetrically with `TIMEOUT_GIT_DIFF`. |

### Embedder (Ollama)

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `EMBEDDER_TIMEOUT` | 1200s | 600s | `src/constants.py` | A 50-text batch on qwen3-embedding-q5km takes ~22s on fast hardware, but can exceed 90s on CPU-only servers when the Ollama queue is busy (e.g., parallel profile workers). 1200s (20 min) gives ample headroom. |
| `EMBEDDER_TIMEOUT_READ_QUERY` | 30s | 30s | `src/constants.py` | Read timeout of a single query embed (MCP search path). The indexer's end-of-run embedder probe uses it too (`pipeline._probe_silent_embedder` through `embed_short`, sent only by a quiet-night run: no vector for the at most `EMBEDDER_MAX_BATCH` retried chunks it sent), so an embedder that accepts and never answers (the realistic hung case) costs it about 96s (3 x 30s read + 2s + 4s backoff), with an upper bound of 216s when every attempt also spends its full 10s connect and 30s write timeouts; never the batch timeout. |
| `EMBEDDER_MAX_BATCH` | 50 | 50 | `src/constants.py` | Unchanged — 50 keeps each batch under 30s on fast hardware, well within any reverse-proxy `proxy_read_timeout`. Increase only on fast local Ollama. |
| `EMBEDDER_RETRY_BACKOFF_BASE` | 2.0s | 2.0s | `src/constants.py` | Base delay for `Qwen3Embedder._embed_one` exponential backoff (delay = min(base * 2**i, max)). Lower on fast local Ollama (e.g. 0.5) to fail fast; raise on flaky LAN to avoid hammering. |
| `EMBEDDER_RETRY_BACKOFF_MAX` | 30.0s | 30.0s | `src/constants.py` | Cap on a single retry sleep so a slow Ollama box doesn't stall the indexer for minutes between attempts. Raise on chronically overloaded GPU hosts. |

### Module lifecycle ledger (ADR-0056)

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `RETIRE_LOCK_WAIT_SECONDS` | 900s | - | `src/constants.py` | How long an indexer ledger write waits for the per-version `retire:<version>` lock a reconcile holds across its deletes. After it the repo (or the version's reconcile) fails with `LifecycleLockTimeout` and the next run retries. Since migration 0007 a repo run that has `needs_rewrite` flags also takes the lock at its start, to read them (`needs_rewrite_snapshot`); a run without flags (most) reads the clock without it and waits only at its ledger commit, as before. The lock is polled (`pg_try_advisory_lock`), so PostgreSQL detects no deadlock: two writers that took the locks of several versions in opposite order would stall until this wait expires. Every writer acquires them sorted (`_hold_versions`), and prod has no repo with ledger rows at more than one version (2026-10-24). |
| `OSM_SHARED_PARSE_BOOTSTRAP_PER_RUN` | 60 modules | - | `src/constants.py` | Budget, per repo per index run, of re-parses (no source change) of a repo's copy of a module another repo also ships that has no complete-parse record yet (after the ADR-0056 deploy). Measured on CE 17.0 (606 modules): ~1.2 s per module parse + graph write before embeddings, so ~75 s extra per repo per run; a CE clone converges in 11 daily runs. 0 disables it (shared-module residue then waits for the modules to change). |
| `LIFECYCLE_AUDIT_QUERY_TIMEOUT_SECONDS` | 120s | - | `src/constants.py` | Per-query server-side timeout (`neo4j.Query(timeout=)`) of every graph read `lifecycle-audit` makes. The audit reads whole versions (orphan Modules, module-less children, profile-less Modules), so the bound is wider than the MCP `NEO4J_QUERY_TIMEOUT_SECONDS` and below the 600s `db.transaction.timeout` backstop. The index run and its reconcile set no per-query timeout. |
| `WEBUI_LIFECYCLE_LOCK_WAIT_SECONDS` | 20s | - | `src/constants.py` | How long a Web UI repo/profile delete or profile rename waits for each per-repo git lock (ADR-0035) and each `retire:<version>` ledger lock (the profile's indexer lock is tried once, not waited for). Kept well under nginx's default 60s `proxy_read_timeout` so the request answers instead of hanging behind an index run's reconcile. On timeout: HTTP 409 with `Retry-After`, nothing changed. |
| `WEBUI_LIFECYCLE_AUDIT_TTL_SECONDS` | 600s | - | `src/constants.py` | How long the admin Module Lifecycle page reuses one version's `lifecycle-audit` report before opening the version runs the audit again ("Run again" ignores it). The state it reports changes only when an index run lands. |
| `WEBUI_LIFECYCLE_AUDIT_TIMEOUT_SECONDS` | 1800s | - | `src/constants.py` | Hard bound of one page-triggered audit (a `lifecycle-audit --all --version <v> --json` child process of the Web UI, one at a time). Past it the child is killed and the page shows the timeout; each graph read inside is still bounded by `LIFECYCLE_AUDIT_QUERY_TIMEOUT_SECONDS`. The page polls, so nginx's 60s `proxy_read_timeout` never applies to the run. |
| `INDEXER_JOB_QUEUED_TTL_SECONDS` | 600s | - | `src/constants.py` | Age after which the Web UI sweep (`JobStore.mark_dead_jobs`, run at start-up and before every Web UI read of job state: repository listing, job list, job status) marks a `queued` indexer job that never started (`started_at` NULL) as `error`, whatever its pid: a live child reports `running` within seconds, so a job still queued past this age never started or died before its first report, and its recorded pid may be gone, reused after a reboot or another user's (#381). Younger rows are left alone so a spawn in progress is never expired. An admin can also clear one at once with `POST /api/jobs/{id}/reset` (same rule, `job_registry.job_staleness`, which also clears a job whose pid is alive but is not its process). Since migration 0004 (#383) the child writes its own `proc_start_ticks` (`/proc/self/stat` field 22) and `boot_id` with its `running` report, and such a row is compared exactly: another boot id (reboot) or other start ticks for the pid (pid reused) - immune to wall-clock steps, and a reuse is caught however soon after the job started. Legacy rows (either column NULL) keep the heuristic: the machine booted, or the pid's process started, more than 120 s after the job started; the slack absorbs wall-clock steps, a forward clock step larger than that while such a job runs can mark that live job error, and a reuse within 120 s is missed - see `_START_SLACK_S`. |

### PostgreSQL connection pool

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `PG_POOL_CHECKOUT_TIMEOUT_SECONDS` | 30s | (new) | `src/constants.py` | How long a `PgPool.checkout()` / `checkout_vec()` waits for a connection another thread returns before it raises `PoolError`. Parallel index workers (`--max-workers`, up to 8) and request threads share one pool (indexer `max_conn=5`); without the wait psycopg2 failed a checkout the instant every connection was in use, which failed a repo whenever its workers wrote embeddings at the same moment. |

### Neo4j writer

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `NEO4J_WRITE_BATCH_SIZE` | 500 | 500 | `src/constants.py` | 500 rows/tx is the proven sweet spot. Decrease if Neo4j GC pauses cause transaction timeouts on underpowered hardware. |

### Neo4j ORM read (MCP tools — ADR-0048)

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `NEO4J_QUERY_TIMEOUT_SECONDS` | 30 | (new) | `src/constants.py` | Per-query driver timeout for the 5 ORM read call-sites in `src/mcp/orm.py`. Wraps Cypher text via `neo4j.Query(text, timeout=...)`. On timeout, surfaces `OrmQueryTimeout` to the tool handler - English error, no Cypher leaked. 30s is safe for per-hop name-dedup queries (measured p99 < 1s on dense graphs); raise only if you observe false timeouts on extremely large profiles. **WARNING: must be > 0. The neo4j driver treats 0 as no-timeout, which silently reverts the #273 zombie-transaction fix. The server refuses to start (SystemExit) if this value is 0.** |
| `ORM_QUERY_MAX_CONCURRENCY` | 8 | (new) | `src/constants.py` | Semaphore cap on concurrent ORM tool executions (resolve_orm_chain / validate_domain / validate_depends / validate_relation). Uses a `threading.BoundedSemaphore` held by the worker thread (not the coroutine) - slot is released only when the thread exits, not when the client disconnects. Prevents pool-drain (#276 pattern). Mirrors `EMBEDDER_MAX_CONCURRENCY` pattern (ADR-0046). **WARNING: must be > 0. A value of 0 makes every ORM-validation tool fast-reject forever. The server refuses to start (SystemExit) if this value is 0.** |
| `ORM_SLOT_ACQUIRE_TIMEOUT` | 5 | (new) | `src/constants.py` | Fast-reject if an ORM semaphore slot is not available within N seconds. Caller receives `OrmOverloaded` structured error (plain string, never `isError=true`). **Must be strictly less than `NEO4J_QUERY_TIMEOUT_SECONDS`** (constraint enforced at startup - server refuses to start on violation). |

### Non-ORM heavy reads (MCP tools - #276 G6)

A separate concurrency pool for non-ORM heavy reads (currently `impact_analysis` fan-out) so a burst
of dense fan-out cannot drain the ORM pool. Uses the same thread-held `threading.BoundedSemaphore`
(cancel-safe) machinery as the ORM pool, via the `@offload_bounded_nonorm` decorator.

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `NONORM_READ_MAX_CONCURRENCY` | 8 | (new) | `src/constants.py` | Semaphore cap on concurrent non-ORM heavy reads. A SEPARATE pool from `ORM_QUERY_MAX_CONCURRENCY` so non-ORM fan-out and the 4 ORM-validation tools cannot starve each other. |
| `NONORM_SLOT_ACQUIRE_TIMEOUT` | 5 | (new) | `src/constants.py` | Fast-reject if a non-ORM read slot is not available within N seconds. Same fast-reject contract as `ORM_SLOT_ACQUIRE_TIMEOUT`. |

### MCP transport (ADR-0049)

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `SESSION_IDLE_TIMEOUT` | 3600s | (new) | `src/mcp/server.py` | Max idle time before an abandoned streamable-http MCP session is reaped. Forwarded to `StreamableHTTPSessionManager` via the `_build_streamable_http_app()` Option B bypass (FastMCP 2.x does not forward the kwarg natively - see ADR-0049). A non-finite or `<= 0` value falls back to the default (a guard logs a warning, since `<= 0` would disable reaping). Ignored under `--transport stdio`. Unrelated to the ADR-0029 session-pin TTL (24h, write-anchored). |

**Startup validation:** `_validate_orm_env()` is called once at `__main__` entry (after `init_dotenv`,
not at import-time to avoid breaking pytest). It performs three checks and calls `SystemExit(1)` if
any fail: `NEO4J_QUERY_TIMEOUT_SECONDS <= 0`, `ORM_QUERY_MAX_CONCURRENCY <= 0`,
`ORM_SLOT_ACQUIRE_TIMEOUT >= NEO4J_QUERY_TIMEOUT_SECONDS`. This ensures the core #273 fix cannot
be silently disabled by a mis-set env var.

**Non-ORM reads (accepted posture):** `src/mcp/server.py` holds ~73 `session.run` calls in total.
Of the hottest, `impact_analysis` is now fully bounded (#278 G5): each of its heavy reads runs
through `_data_bounded` / `_single_bounded`, which wrap the Cypher in
`neo4j.Query(timeout=NEO4J_QUERY_TIMEOUT_SECONDS)` (per-query timeout), and the whole tool is wrapped
by the `@offload_bounded_nonorm` decorator (concurrency cap, see below). The remaining bare
`session.run()` calls (e.g., the `_resolve_model` ranking query at `src/mcp/server.py:1941`) still do
NOT have a per-query timeout. This is accepted: all run in `@offload` worker threads (no event-loop
wedge); `db.transaction.timeout=600s` backstops all. A slow non-ORM traversal can pin a
`asyncio.to_thread` pool thread up to 600s under fan-out, but this is degraded throughput, not a
#273-class zombie. Extending the per-query `_bounded()` wrapper to the `_resolve_model` ranking query
is the remaining follow-up item (TASKS.md).

**Neo4j `db.transaction.timeout` — now wired into IaC (ADR-0048 D7 / issue #276):**

`NEO4J_db_transaction_timeout=600s` is set in `docker-compose.yml` (`services.neo4j.environment`)
and mirrored in `.github/workflows/nightly-smoke.yml` (all three Neo4j service containers). Any
`docker compose up` or `docker compose recreate` now applies the backstop automatically — it is no
longer a manual pre-deploy ops step.

**Why 600s, not 60s:** The 30s per-query driver timeout (above) handles ORM tool runaway.
The global `db.transaction.timeout` must accommodate legitimate long-running indexer transactions:
- `retire_modules` / `prune_module_children` (ADR-0056; they replaced the batched
  `delete_modules_scoped` and `gc_stale_modules`) run every step as `CALL {} IN TRANSACTIONS OF
  NEO4J_DELETE_BATCH_ROWS ROWS` (default 10000) with transient-error retry, so each INNER batch
  stays well under 600s. BUT the OUTER coordinating transaction of `CALL IN TRANSACTIONS` is itself subject to `db.transaction.timeout` (verified on Neo4j 5.26.25 -
  see ADR-0048 D10 / M6): a very large repo delete whose TOTAL elapsed exceeds the timeout still has
  its outer tx terminated part-way (recoverable + idempotent: the next reconcile or a retried Web UI
  delete removes what is left, and the ledger row stays `retire_pending` until the delete finished).
- `_write_parse_result` is one transaction per ParseResult with hundreds of sequential `tx.run`
  calls; 60s is not safe under concurrent load.

600s kills zombie ORM transactions (which ran 19-24h before this fix) while leaving indexer
headroom. For an exceptionally large repo delete or the one-off mesh-cleanup script, temporarily
raise/disable the timeout (`CALL dbms.setConfigValue('db.transaction.timeout','0')`, re-enable
after) rather than relying on the 600s ceiling.

**Bare-metal / systemd deployments (no Docker Compose):** apply dynamically and persist:

```cypher
CALL dbms.setConfigValue('db.transaction.timeout', '600s')
```

Then add `db.transaction.timeout=600s` to `neo4j.conf` so the value survives a service restart.

### Web UI operations

| Env var | Default | Was | File:line | Reasoning |
|---------|---------|-----|-----------|-----------|
| `APPLY_PRESET_TIMEOUT` | 120s | 60s | `src/web_ui/routes/operations.py` | apply-preset registers many repos in PostgreSQL; 120s handles large profiles without blocking the API server. |

---

## Recommended values for heavy-load reindex (v8→v19)

```env
# Reindex knobs — tune on the indexer host, not the MCP server host
TIMEOUT_GIT_CLONE=7200       # 2h — for very large repos or slow network
TIMEOUT_GIT_DIFF=60          # 60s — for repos on NFS or very slow disk
TIMEOUT_GIT_SCAN=60          # 60s — symmetric with TIMEOUT_GIT_DIFF
EMBEDDER_TIMEOUT=1800        # 30 min — when Ollama is CPU-only + queue is busy
NEO4J_WRITE_BATCH_SIZE=250   # 250/tx — if Neo4j GC pauses exceed 30s
```

---

## Systemd unit timeouts

The long-running service templates in `docs/deploy/` (MCP, Web UI, Astro) include:

- `TimeoutStartSec=60` - services start quickly; 60s is generous.
- `TimeoutStopSec=30` - allow in-flight requests to drain before force-kill.

The oneshot units have their own limits:

| Unit | `TimeoutStartSec` | `TimeoutStopSec` | Reasoning |
|------|-------------------|------------------|-----------|
| `odoo-semantic-reindex.service` | `0` (none) | `60` | A run can take hours; never kill it. SIGTERM ends a run within ~20s, multi-worker runs included (`src/indexer/stop.py`). |
| `odoo-semantic-backup.service` | `1h` | default | A backup takes ~13 min; the bound keeps a hung export from holding back the reindex, which is ordered `After=` it. `After=` only holds the reindex while a backup start job exists (queued or running); in the 30s `RestartSec` gap after a failed attempt none does, so the reindex starts, and the backup's `ExecCondition=` then fails (exit 255, mailed through `OnFailure=`) any attempt made while the reindex unit, or any `python -m src.indexer` writing process of the unit's user (a Web UI job), runs, and also when it cannot tell (fail-closed). After 3 refused attempts the unit is `start-limit-hit`: `systemctl reset-failed` before a manual start. |
| `odoo-semantic-lifecycle-audit.service` | `2h` | default | Dry-run audit, bounded. |
| `osm-alert@.service` | `180` | default | Alert mail delivery. |

An index run started from the Web UI is a **detached subprocess** (`spawn_indexer_subcommand`), not a systemd unit, so no systemd timeout applies to it; it runs until completion or until the PID is signalled.

---

## Nginx proxy timeouts

See `docs/deploy/nginx-m8.conf` for the full config. Key locations:

| Location | `proxy_read_timeout` | Reasoning |
|----------|---------------------|-----------|
| `/api/` | 300s | apply-preset (120s default) + server-side queue time |
| `/` (Astro) | 120s | SSR renders; raised from 60s in original nginx.conf.example |
| `/mcp` | 3600s | MCP SSE sessions can be long-lived |
| `/health` | 5s | Fast check; fail fast |

---

## No SQL `statement_timeout`

The indexer does not set `statement_timeout` on PostgreSQL connections. All write operations are bounded by Neo4j transaction size (`NEO4J_WRITE_BATCH_SIZE`) and the Postgres advisory lock is non-blocking (`pg_try_advisory_lock`). If you observe long-running Postgres queries (e.g., from the pgvector ANN search), set `statement_timeout` in your Postgres config (`postgresql.conf`), not in application code.
