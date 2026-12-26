# Changelog

All notable changes to Odoo Semantic MCP are documented here.

> **Release policy note (updated 2026-06-30):** Early releases were inconsistently tagged -
> at the time only v0.2.0, v0.3.0, v0.5.0, and v0.13.0 had tags; v0.11.0/v0.11.1/v0.13.1
> shipped untagged and v0.12.x was skipped entirely (no code or release at that version).
> Historical `[Unreleased]` blocks that preceded an untagged release were relabelled
> as `[Merged into vX.Y.Z]` in this file to preserve history without misleading the reader.
> **This policy is now honored: every release v0.14.0 through v0.18.0 is tagged** (`git tag vX.Y.Z && git push --tags` immediately after merge).

## [Unreleased]

Odoo 20.0 support: 20.0 joins the surveyed series v8-v20 with its own index-core source layout, curated data and parity tests; models built on `models.CachedModel` are indexed; spec tools answer `Status: not_indexed` instead of "not found" on a version index-core has not run for (#404); admin UI job visibility (#403). Migration `0008_odoo_20_base_profile` (data only). No tool or resource change (31 tools, 9 resources).

Source-truth wave: parser / writer fixes for lost INHERITS and EXTENDS_TMPL edges, an entity prune decided by source evidence instead of a mass gate (ADR-0057) and, in its phase 2, every other lifecycle deletion decided by git evidence (no human approval anywhere), issue #383 items 1 to 4 (failure alerts mailed to the admins, a failed first clone retried by the index run, the CLI embedder timeout, exact job process identity) profile tenant correctness (#385) and the #380 follow-ups (auto_install in install sets, cross-version renames and N:1 merge successors, the admin Module Lifecycle page, paged test-class hierarchy, weekly re-sync of the curated CLI flags and module renames). Migrations `0004_indexer_jobs_proc_identity` (additive, two nullable columns), `0005_profile_tenant_backfill` (data only, no schema change) and `0006_module_presence_successor_merge` (widens one CHECK constraint), independent of each other; Astro rebuild; MCP + Web UI restart; two manifest/git-only backfills (`ops/backfill_auto_install.py`, `ops/backfill_successors.py`). No tool or resource change (31 tools, 9 resources). The parser fixes take effect on the graph only after `index-repo --full` of the affected profiles (an incremental run skips unchanged repos); see the PR's backfill plan.

### Added

- **Admin "Profiles & Repositories" workspace (#410):** `/admin/repos` is a two-pane page: profiles grouped by Odoo version with search and filters on the left, the selected profile (kept in `?profile=`) on the right with one status banner and one "Index profile" action. "Add repositories" takes several repositories at once, copied from another profile or pasted as URLs, previews what will be added or refused and why, and offers "Add N and index profile". New endpoints: `POST /api/repos/profiles/{id}/repos` (1-50 rows, one result per row: `added`, `duplicate`, `invalid`, `error`; starts no clone) and `POST /api/repos/profiles/{id}/index`. `GET /api/repos/profiles` gives each repository `checkout`: `present`, `missing` (the next index run clones it), `unavailable` (no checkout and OSM does not make one: a cloned checkout that vanished, a by-path registration that is not there) or `cloning` (a git operation holds the repository's lock), from one rule (`clone_ops.checkout_state`) that the index run, clone-all and `manager clone-profile` share.
- **Odoo 20.0 is a surveyed series (v8-v20).** One SSOT for the surveyed range, `src.constants.SURVEYED_MIN_MAJOR..SURVEYED_MAX_MAJOR` (now 8..20), read by `framework_bases.is_out_of_catalogue`, the `test_base_classes` renderer and the parity tests (`tests/_odoo_checkouts.SURVEYED_MAJORS`); supporting the next series is one constant plus that series' curated data, and the parity tests stay red until every piece exists. index-core follows the 20.0 source layout: `odoo/tools/safe_eval.py` became the package `odoo/tools/safe_eval/`, read through what its `__init__.py` re-exports (star imports honour `__all__`), so `odoo.tools.safe_eval.*` keeps its import-path qnames; `Query` is read from `odoo/orm/query.py` under its cross-version qname; the 20.0 API `odoo.models.CachedModel` and `odoo.api.ormcache` are indexed. On the upstream 20.0 checkout index-core yields 682 CoreSymbols (19.0: 668), with no logical module of 19.0 left unresolved. Curated 20.0 data, each checked against odoo/odoo 20.0 by its parity test: `cli_flags_20.0.json` (30 commands incl. the new `duplicate`, `populate` now shipped by the `populate` addon, `module list`, `--dry-run`, `db load --move`; global flags from the `sync_cli_flags.py` oracle incl. `--stop`, `--db-system`, `--unsafe-policy`, and `--syslog` deprecated with successor `--log-config`); `lint_rules_20.0.json` (75 curated rules: 19.0 rules re-verified against 20.0 - those whose premise is false at 20.0 dropped, e.g. `_sql_constraints` advice, `Html(sanitize=...)` default, ruff E501 which `ruff.toml` ignores; messages rewritten to the 20.0 API; new rules for `ir.access` / `ir.access.csv`, the removed ACL and recursion helpers, `toggle_active`, `registry.clear_cache`, Owl 3 `useProps` and the `useEffect` selectors of the 20.0 `eslintrc`), so `lint_check(odoo_version='20.0')` no longer answers "pending curation"; `tools_symbols_20.0.json` (`ustr` gone, `odoo.tools.ormcache` a deprecated alias of `odoo.api.ormcache`, `BinaryValue`/`BinaryBytes`; the `parse_tools_symbols` oracle now sees the v20 `safe_eval/` and `cache/` packages and names served by `odoo/tools/__init__.py`'s `__getattr__`, output for 8.0-19.0 byte-identical); a v20 era in `framework_bases` (`SingleTransactionCase` removed, replaced by `TransactionCase`; new `CrossModule` base); 20.0 facts in `_DEPRECATED_API_SYMBOLS` (ACL/recursion family and `toggle_active` removed at 20.0 via a new `later` transitions field, `read_group` signature change at 20.0, nine names first deprecated at 20.0 such as `_check_access`, `left_join`, `escape_psql`); Bootstrap/SCSS table entry (`bootstrap_versions.json`: Bootstrap 5.3.3, Owl 3, no jQuery/QUnit lib); `patterns.json` audited for 20.0 - 49 patterns wrong at 20.0 (Owl 2 `useState`/`static props`, `ir.rule`/`ir.model.access` now `ir.access`, `_sql_constraints`, the 19.0 `read_group`/`safe_eval` shapes, `ir.property`, `<tree>`) or citing a file gone at 20.0 end at `odoo_version_max: "19.0"`, and 32 new 20.0 patterns quote 20.0 source verbatim (Owl 3 `useProps`/`proxy`/`signal`/plugins, `models.Constraint`, `odoo.api.ormcache`, `CachedModel`, `card` views, `ir.access.csv`), so `suggest_pattern` at 20.0 serves 103 patterns and none it serves for 8.0-19.0 changed; a dev-box guard checks every pattern served at 20.0 cites a file and line that exist at 20.0. Migration `0008_odoo_20_base_profile` seeds the shared `odoo_20` base profile on a fresh install (no-op where it exists). The `card` view type (new at 20.0) is recognised.
- **Install sets include auto_install (#380 item 1):** the registry threw away the manifest `auto_install` trigger list (coerced to a bool), so no answer saw the modules Odoo installs on its own (19% of core modules at v8, about 60% at v19). `Module.auto_install_triggers` now stores the triggers as Odoo resolves them per version (`registry.auto_install_triggers`, checked against `odoo/modules/module.py`, `ir_module.py` `button_install` and `modules/db.py` `initialize` of v8-v19): v8-v12 any truthy value (a list included) waits for every `depends`, and a legacy `active` key replaces `auto_install`; v13+ a list is the trigger set (a trigger that is not a dependency is dropped with a warning), `True` = every `depends`, `[]` = installed at database creation only; v13-v14 still read `active` as a fallback; v19 turns an empty `depends` into `['base']`. `Module.auto_install` follows Odoo's flag (`is not False`, so `[]` counts), and the legacy regex manifest fallback keeps the flag. New `src/mcp/install_set.py` runs Odoo's install rule (depends closure, then the auto_install fixpoint: all triggers installed, at least one installed by this request, the module's whole depends closure available in the caller's scope; a fresh database's own auto-installs are the baseline and are not reported), bound in `src/mcp/describe.py` to per-hop Neo4j reads (no variable-length path, ADR-0048) behind `owned_pred` (ADR-0034 choke-point). `module_inspect(method='dependencies')` adds an "Auto-installed with this module" branch (each row says which triggers fired, or which auto-installed module it is a dependency of) and names candidates left out because a dependency is not indexed in scope; `impact_analysis` adds "Auto-installed with the defining module ..." (listed apart, not counted in the risk score). Nodes indexed before this change (`auto_install = true`, no triggers) fall back to their `DEPENDS_ON` targets, exact for the boolean form. No new tool or parameter (31 tools, 9 resources).
- **Cross-version renames and merges (#380 item 2):** `check_module_exists('sale_coupon',
  '16.0')` now answers `Renamed to: sale_loyalty (at 16.0, via OpenUpgrade apriori)`, and a
  chain reads `website_sale_coupon_delivery -> website_sale_loyalty_delivery (16.0) ->
  website_sale_loyalty (17.0, merged)`. Data: `src/indexer/spec_data/module_renames.json`
  (848 edges, OCA/OpenUpgrade 8.0-19.0; 20.0 has no apriori yet), generated by
  `scripts/sync_module_renames.py --check|--write` (ast, never executed; repo, branch, commit
  and path per branch block) and kept current by the weekly `module-renames-resync.yml` PR
  job. apriori is a claim: an edge is shown only when the caller's scoped index has the old
  name at N-1 and at no version from N to the asked one, and the new name at N, hop by hop
  (the reuse trap `sale_coupon -> coupon` at 14.0, while sale_coupon still ships at 14-15,
  never validates). No query at all for a name without an edge; tool surface unchanged
  (31/9).
- **"Merged into" for N:1 merges (#380 item 3):** when the commit that removed a module moved
  at least half of its files (git `diff -M` pairing, inclusive) into ONE module directory that
  existed before the commit and still exists after it, the ledger records the successor with
  the new source `git_merge` and `check_module_exists` / `describe_module` answer
  `Merged into: viin_ai (git merge)` with a Next hint to it. Git alone decides
  (`lifecycle.merged_into`); the commit subject is only cross-checked and logged. Root cause of
  the gap: the target's manifest is only modified, so the A/D/R manifest list never offered it.
  A merge target is shown only to a key that can see a module of that name (viin_ai later moved
  to a private repo); otherwise it is omitted. Migration 0006 widens
  `ck_module_presence_successor_source`; `ops/backfill_successors.py` fills rows retired
  before (dry run by default).
- **Admin Module Lifecycle page (`/admin/lifecycle`, #380 item 4):** visibility only, no approve or retire control (ADR-0057). Per repository: ledger counts (present / excluded / retired / pending), indexed HEAD vs ledger HEAD, the last run's `lifecycle_attention`, clone state and a missing checkout. Per Odoo version: the latest retirements with the removing commit and the successor ("Renamed to" / "Merged into"), and, on opening the version, its `lifecycle-audit` dry-run report: parser gaps, unproven drops, kept orphans, the shared-module bootstrap backlog and what the next index run removes by itself. API (global admins only, `is_admin_session` on every request, 403 otherwise): `GET /api/admin/lifecycle`, `GET` / `POST /api/admin/lifecycle/audit/{version}` (`?force=true`). The audit is the weekly timer's command narrowed to one version (`lifecycle-audit --all --version <v> --json`) run as a killable child process of the Web UI, one at a time, its report reused for `WEBUI_LIFECYCLE_AUDIT_TTL_SECONDS` (600) and bounded by `WEBUI_LIFECYCLE_AUDIT_TIMEOUT_SECONDS` (1800); each start is an admin audit-log row (`lifecycle.audit_run`). New store read `ModulePresenceStore.recent_retirements`.
- **`test_class_inspect(method='hierarchy')` pages the subclass list (#380 item 5).** New `start_index` (zero-based, default 0) and `limit` (default 20, clamped to 1-50) parameters follow the ADR-0028 convention `model_inspect` / `module_inspect` / `profile_inspect` already use. The subclass count line states the true total and the shown range (`Subclassed by: 1302 test classes (showing 21-40)`); a truncated page ends with the exact `start_index` of the next page, and a cursor past the end names the last real page instead of an empty list. The Cypher slice is `children[$skip..$skip + $cap]` over the existing total order (`module`, `name`), so consecutive pages never overlap or skip a subclass. `method='summary'` keeps its fixed 6-row preview and ignores both parameters. Tool count stays 31 (the tool's JSON schema gains two optional parameters); the `odoo://{version}/test/{module}/{class_name}` resource shares the code and stays on the summary view, unchanged. Replaces the old dead-end "and N more - use `find_test_examples`" row, which could never reach the other 1300 subclasses of `TransactionCase@17.0`.
- **Weekly re-sync of the curated CLI-flags data, with recorded provenance (#380 item 6, ADR-0055).** `scripts/sync_cli_flags.py --check|--write` (library: `src/indexer/cli_flags_sync.py`) regenerates the GLOBAL flags of each `spec_data/cli_flags_<version>.json` from the real `tools/config.py` with the same parser the indexer uses: `--check` exits 0 in sync / 1 on drift / 2 on a broken input (missing branch, wrong or modified checkout, a parse that finds no flags); `--write` rewrites only the drifted files. A compared field (`status`, `default`, `type`, `help`) changed upstream is updated, a flag that exists in source but not in the file is added (its `replacement_flag_name` / `env_name` / `posix_only` need hand-curation, the report says so), and a curated flag the parser does not find is only reported - removed upstream and parser blind spot (`PosixOnlyOption(...)`) look the same and are a human call. Per-command flags have no oracle (`cli/*.py`), are never modified, and their per-version count is printed. Each file now carries a `_global_flags_provenance` block (source repo, branch, commit, file, oracle) - stamped from the official `odoo/odoo` 8.0-19.0 heads at the time of this change, where the data already matched source field for field. New workflow `.github/workflows/cli-flags-resync.yml` (Mondays 03:17 UTC and `workflow_dispatch`) shallow-and-sparse clones only `tools/config.py` per curated branch, runs `--check`, and on drift pushes ONE bot branch and opens or refreshes ONE pull request over the REST API (falls back to one issue if Actions may not open PRs); it never auto-merges. The field-by-field diff moved from `tests/test_cli_flags_content_parity.py` into `cli_flags_sync.diff_global_flags` so the test and the generator share one definition of drift.

### Fixed

- **A clone directory is a repository's checkout only when that repository made it (#413, #416):** `clone_ops.checkout_state` answers from the row (its clone finished there, or it was indexed from there) and the origin of the clone, for every reader: the index run, clone-all, the lifecycle audit, reconcile and the repository listing. A clone in progress is not a checkout; a row never indexes, fetches or replaces a directory another row records, and never adopts one nobody records (a profile name freed by a rename or a delete no longer hands a tenant another tenant's checkout). A clone is made beside its place and moved in when complete, so a clone that fails leaves the disk as it was. Editing the URL of a cloned repository makes the next index run (or clone-all) clone the new URL and remove the clone of the previous one once the new clone is in place; editing its branch is fetched in the existing clone, also when a tag carries the branch's name; either edit clears `head_sha`, so the repository is indexed in full once, and a run that was indexing the repository during the edit does not mark it indexed. An index run that finds a repository's git lock held waits for it up to `indexer.git_clone_timeout_seconds` and then reports the repository as not indexed (exit 3) instead of ending as a success without it.
- **OSM clones and fetches from allowed hosts only (#414):** the setting `indexer.git_allowed_hosts` (default `github.com`, `gitlab.com`, `bitbucket.org`, the hosts whose SSH keys are pinned) is the one rule (`git_utils.git_host_problem`), applied when the Web API registers or edits a URL and on every clone and fetch into a clone directory; a checkout registered by path is not judged. clone-all and `clone-profile` clone a `file://` URL like any other (`localhost` must be an allowed host) instead of recording its directory as cloned. git follows no HTTP redirect and downloads no LFS object. A non-admin who edits a repository's URL to another SSH URL gets the shared access key for it, never a key an admin chose for the previous URL. **Upgrade:** add every self-hosted git host your repositories use to the setting before the first index run, and register the final URL of a repository whose URL redirects (a renamed repository, a GitLab URL without `.git`); such a repository is otherwise not fetched and its run exits 3.
- **Deleting a profile other profiles inherit from changes nothing (#416):** the delete answers 409 with the child profiles' names before any index data is removed (it removed the data and then failed on the row); `delete-profile` on the command line prints one line. Routes that wait for a profile row do so off the event loop.
- **Times are stored with their zone and shown in the viewer's zone (#416):** migration `0009_timestamps_with_zone` turns the nine zone-less columns (`repos.last_indexed_at` and `created_at`, `api_keys.created_at` and `last_used_at`, `profiles.created_at`, `ssh_key_pairs.created_at`, `webui_users.created_at`, `usage_log.called_at`, `embeddings.indexed_at`) into `TIMESTAMPTZ`; on a UTC server no table is rewritten. Every page formats times through `site/src/lib/time.ts`. **Upgrade:** run `python -m src.db.migrate` before restarting the services, without `PGTZ` set.
- **An index job whose lifecycle needs an operator is not shown as done (#412):** a Web UI job of a run that exits 3 ends with status `attention` and what needs attention in `error_msg` (migration `0010_indexer_jobs_attention`); the Jobs list, the profile banner and the account page show it (tenant members see a fixed sentence). The Operations page and the deploy guide name the log file the shipped reindex unit writes to.
- **Repository registration and clone state (#410):** the Web API registers only `https://`, `http://`, `ssh://` and `git@host:path` URLs whose last segment names a directory (`git_utils.repo_url_problem`; a local path, `file://`, an option-like string or a URL ending in `/..` is refused on add, batch add and edit), and `git clone` receives the URL after `--`. A profile holds one repository per clone directory (`CloneDirConflictError`, 409). Every index start (repository, profile, re-embed, index-all) answers 409 while a git operation holds a repository's lock, read from `pg_locks` and not from `clone_status`, so a cloner that died blocks nothing. A profile renamed before its first index run is still cloned by that run; a directory a killed clone left behind is not taken for a checkout; computing a clone path creates no directory. A failed clone or fetch records git's own line (URL credentials masked) instead of an exit status, and the repository's clone log holds the latest attempt whoever made it. `core-symbol-counts` answers 0 for a version with no core symbol and `{}` only when the graph did not answer.
- **Admin browser tests run in CI (#415):** the `api_server` fixture takes the session's test database instead of the `PG_TEST_DSN` environment variable, which CI never set, so the whole `tests/browser/admin/` suite was skipped while the job reported success; the job now fails when a test of the suite is skipped.
- **Nightly prod-liveness probe (#411):** a probe that cannot connect prints curl's exit code and error instead of a bare `000`.
- **`lint_check` flagged correct code:** a rule without a `code_pattern` regex fell back to matching any line that shared two words with the rule's message, and those rules are exactly the ones whose message is written in the vocabulary of correct code. A correct `_inherit` extension was reported as W8115 "New model class is missing `_name`" and W8172 "`search()` override must return a recordset"; correct `create`/`write`/`copy` overrides that call `super()` were reported as W8161/W8162/W8176 "does not call `super()`" (every curated catalogue 17.0-20.0); a v10+ `models.Model` class fired W8110 "deprecated `_columns`" and W8113 "`osv.osv` base class", and `--gevent-port` fired W8212 "`--longpolling-port` removed". The hits on real violations were the same word coincidences, so none is lost. `lint_check` now reports a rule only where its line pattern matches, and ends with `Not checked: N of M rules have no line pattern` (missing keys, missing `super()` calls, cross-file references need the whole file; real pylint-odoo stays the gate). Findings keep the `[pattern]` label; `[fuzzy]` is gone and the banner reads "Line-pattern matcher". ADR-0048 D9 amendment. No tool or resource change.
- **Odoo 20.0 models built on `models.CachedModel` were dropped (res.currency, res.lang, res.country, website, uom.uom; res.company kept only its extensions' view):** the Python parser recognised a model class only by the bases `Model`/`TransientModel`/`AbstractModel`/`BaseModel`, so a 20.0 definition `class ResCurrency(models.CachedModel)` with no `_inherit` was skipped with all its fields and methods, and `model_inspect('res.currency', '20.0')` named `account` as the defining module with 5 fields. `CachedModel` is now a model base (`parser_python`, `prune_evidence`, the core ORM base set). Takes effect on the graph after `index-repo --full` of the 20.0 profiles.
- **`cli_help` / `lookup_core_api` / `api_version_diff` / `find_deprecated_usage` read an unindexed version as "absent" (#404):** on a version index-core had not run for, every command and flag came back "not found", a symbol "not found" or "removed in <version>", and the deprecated-usage scan reported a clean bill, so a client dropped a real flag (`--skip-auto-install` on 20.0). A miss now checks whether the version's catalogue exists (`src/mcp/catalogue.py`) and, when it does not, answers `Status: not_indexed` with a warning that this is not evidence of absence; a miss on an indexed version still answers "not found". No new tool or parameter (31 tools, 9 resources).
- **Core API signatures lost positional-only and keyword-only parameters:** `lookup_core_api('safe_eval', '19.0')` showed `safe_eval(context)`. Signatures now list every parameter with the `/` and `*` markers (`safe_eval(expr, /, context, *, mode, filename)`); re-run index-core for every version so `api_version_diff` compares like with like.
- **Admin UI: Index on a repository ran the whole profile, and job state and errors were hard to read (#403):** the button now reads "Index profile" (it indexes every repository of the profile, one job). A click while a run of that profile is in progress (lock held by a Web UI job, the CLI or the nightly reindex, or a queued/running Web UI job of the profile or of `all`) answers 200 `already_running` naming the run when that run covers the repository, and 409 naming it when the repository was added after the run read its repository list - never a second job. `GET /api/repos/profiles` drops `last_job` (the profile's last job on every row, contradicting "Last indexed") for `index_run`, the run indexing the profile now with `covers_repo`; the Repositories page shows one "Index status" per repository from its own row (written by every index run): Indexing (job or outside run, live step), Failed (expandable error), Indexed (time), Not indexed. New admin-only `GET /api/jobs?limit=` (job history, raw errors); Operations -> Jobs lists every job instead of this browser session's, each with its error and log. Dead jobs are swept with the same `job_staleness` rule before every Web UI read of job state, not only at start-up, and the sweep never overwrites a job that reported its own end meanwhile. Job logs move from the temp dir (hidden by the unit's `PrivateTmp=true`) to `INDEXER_JOB_LOG_DIR` (default `~/.local/share/odoo-semantic-mcp/job-logs`, `0700`/`0600`, pruned after `INDEXER_JOB_LOG_RETENTION_DAYS`=30); `index-repo` jobs run `--verbose`; `GET /api/jobs/{id}/status` returns the log path and its last 32 KiB to admins only (`log`). No migration.
- **Clone logs were written to the Web UI's private /tmp (#403, same PrivateTmp defect):** both clone spawns (adding an SSH repository, "Clone all") now write `osm-clone-<repo id>.log` to `INDEXER_JOB_LOG_DIR` with the job logs (`0700`/`0600`, same retention), through one helper (`spawn_cloner`); `GET /api/repos/repos/{id}/clone-status` returns the log path and its last 32 KiB to admins only (`log`), shown as "Clone log" in the Repositories Clone cell.
- **Backup logs were written to the Web UI's private /tmp (#403, same PrivateTmp defect):** a backup started from Operations now writes `osm-backup-<job uuid>.log` to `INDEXER_JOB_LOG_DIR` with the job and clone logs (`0700`/`0600`, same retention); the progress stream reads it from there, and the admin-only `GET /api/operations/backup/{job_id}/status` adds the log path and its last 32 KiB (`log`). A log identifier is normalised (int or uuid) before it names a file.
- **A Web UI lock peek could make a starting index run fail (#403 follow-up):** `indexer_is_running` (reset-embed, index-all, profile and repository delete) took and released the profile lock, so a run trying its lock in that window failed with "Indexer already running" (`_indexer_lock` does not wait). It now reads `pg_locks` without taking any lock (`src.db.pg.advisory_lock_holders`, shared with the repository listing's run view), counting only locks of its own database (advisory locks are per database, `pg_locks` lists the whole cluster).
- **An index run failed a repo when its parallel workers wrote embeddings at the same moment ("connection pool exhausted"):** `PgPool` wrapped psycopg2's `SimpleConnectionPool`, which is not thread-safe and raises `PoolError` the instant every connection is in use, while parallel repo workers (`--max-workers`, up to 8) and request threads share it. It now wraps the thread-safe `ThreadedConnectionPool`, and a checkout waits up to `PG_POOL_CHECKOUT_TIMEOUT_SECONDS` (30) for a returned connection before it raises `PoolError`.
- **Curated version data of Odoo 8.0-19.0 contradicted the odoo/odoo source; every curated table is now checked against the real checkout of every surveyed series (8.0-20.0):**
  - `cli_help`: every version lists its `help` command and its addon commands; command descriptions are the class docstrings; the missing per-command flags are present (`scaffold --name/--dest`, `populate`, `tsconfig --addons-path`, `neutralize --stdout`, the 9 `obfuscate` flags, `db load --move` at 17-19); defaults are the source values (numeric, list and boolean ones were lost); `env_name` and `posix_only` follow the source (`--config` reads `OPENERP_SERVER` at 8-9, `--dev` reads `ODOO_DEV` at 19, only real `PosixOnlyOption` flags are POSIX-only). The CLI parser reads Python-2 command files, `Help` in `command.py`, addon `cli/` commands, `PosixOnlyOption` options and `env_name=`; oracles compare commands, sub-actions and per-command flags with every version's source. A multi-line command description or flag help no longer breaks the answer tree.
  - `lint_check`: rules whose premise is false in source are gone at the versions where they are false (W8178: `Html` sanitizes by default since 8.0; W8177/W8204 on `_sql_constraints`, unsupported at 19.0; ruff E501, ignored by `ruff.toml`; `no-var`/`no-console`, selected by no ESLint config; W8184 and others that flagged correct core code); the remaining rules state the real boundary of each version (`api.multi`/`api.one` gone at 13.0, `_constraints` read through 12.0, `env.company` from 13.0, `depends=` from 12.0, Python-2-valid fix templates at 10.0). `tests/test_lint_rules_source_parity.py` guards every curated (version, rule) pair. Live ESLint rules get the curated message when they carry none.
  - `lookup_core_api` for `odoo.tools`: signatures and statuses of 8.0-19.0 match the source (`ustr(value, hint_encoding, errors)`, deprecated from 18.0; `html2plaintext`/`plaintext2html`/`format_amount`/`get_lang` parameters; `html_escape` is `html_escape = markupsafe.escape` from 15.0 and is not deprecated at any version - Odoo core calls it throughout 17.0-20.0; `pycompat` curated at 19.0 as deprecated, the module still imports). The parity test checks parameters, defaults, aliases, constants and deprecation markers in both directions for every version, with no exemption.
  - `suggest_pattern`: 129 older patterns re-verified at every version of their window - wrong idioms, invented gotchas (e.g. `ir.autovacuum._gc_attachments()`, which exists at no version), version boundaries (`@api.depends_context` from 13.0, `model_create_multi` from 12.0, `models.Constraint` from 19.0, `ir.property` through 17.0) and `file_ref`s that held other code corrected; windows narrowed where an idiom changes, with 15 per-window twins. New optional `illustrative: {reason, anchor}` marker for condensed snippets. `tests/test_pattern_catalogue_versions.py` checks every pattern at every served version (file and line, quoted lines or anchor, core symbols, API availability).
  - `/bootstrap` table: entry points that do not exist at 8, 9, 12-15 replaced by the real ones; 8.0 compiles Sass (`SassAsset`), not LESS; drifting file counts removed. New `tests/test_bootstrap_versions_source_parity.py`.
- **Curated CLI fields never reached the graph when index-core read a source checkout:** `parse_cli_flags` kept the flag parsed from `tools/config.py` and dropped the curated entry of the same flag, so the fields only curation provides (`replacement_flag_name`, `env_name`, `posix_only`) were lost on every version (16 on 19.0, e.g. `--config` without `ODOO_RC`; on 20.0 `--syslog` without its successor `--log-config`). The parsed flag now keeps its source values and takes those fields from the curated entry. Takes effect at the next `index-core` per version.
- **`test_base_classes` told 17.0-19.0 authors to use the removed `SavepointCase`:** BaseCase's guidance listed SavepointCase as a concrete subclass at every version; it now names only the subclasses that exist at the version (SavepointCase through 16.0, SingleTransactionCase through 19.0).
- **Hoot mock-server models declared with `models.ServerModel`** (v19+, the usual shape of `mock_server/mock_models/*.js`) were missing from `JsTestSuite.mock_models`.
- **A pattern the embedder refused lost its embedding and was never retried:** the pattern pgvector write (`seed_patterns._write_pgvector_with_embedder`, also behind `_write_pgvector` of the `seed-patterns` CLI / Web UI job) deleted every `pattern_example` row and inserted only the chunks the embedder returned, so a chunk it refused (a 504 or a timeout) lost its row; with no vector at all it wrote nothing, and both callers (`run()`, the nightly auto-reseed, and `main()`) stamped the `patterns_pgvector` sentinel anyway, so the reseed skipped the patterns until the catalogue changed or `--force`. The write now upserts the embedded chunks, keeps the existing row of a refused chunk, and deletes the rows of patterns no longer in the catalogue (full-catalogue loads only: a `--version` seed used to delete every other version's pattern rows, and now deletes nothing, like the Neo4j R1 prune). It returns a `PatternEmbedResult`; the sentinel is stamped only after a complete write, so the next reseed retries (a WARNING says how many chunks failed; `run()` reports `embed_failed`, the CLI job ends `done` with an `incomplete: ...` note). The write runs under the unrestricted RLS write scope like the module writer. The admin-CRUD path already invalidates the sentinel and needs no change; the Neo4j side has no such flaw (a failed write raises before its sentinel is stamped). ADR-0007 D6-split amended.
- **A module whose embeddings were incomplete stayed incomplete:** when the embed endpoint refused some chunks of a module (a 504 or a timeout, prod 2026-10-21 while the GPU was shared with a chat model), `writer_pgvector._embed_chunks_resilient` dropped them after its batch retry and per-chunk fallback and `write_module_embeddings` only set `parse_health.embeddings_incomplete`, which nothing turned into a retry: the next incremental run skipped the module at its unchanged HEAD, so the missing rows (or stale vectors) stayed until a new commit or `--full`, and nobody was told. `index_repo` now flags every present module with incomplete embeddings `needs_rewrite` (`pipeline_repo._embedding_retry_names`), on every run it stays incomplete (an embed failure is transient, so no once-per-state rule) and leaves it out of the run's cleared rewrites, so the next run re-parses and re-embeds it and the flag clears only after a complete embed. One WARNING per repo and one `lifecycle_attention` line name the modules (first 10 plus the total); it is never an exit 3 or an alert mail (an embedder down for the whole run stays `outages: embedder_down`). `reembed-stubs` had the same gap (a partially embedded module had rows again, so a second run no longer selected it, and was counted re-embedded): it now names such modules in a WARNING, in its summary (`modules_incomplete`) and on stderr, and flags them `needs_rewrite`. Embedder wire format, timeouts, batch size and the "0 usable vectors keeps the existing rows" guard are unchanged. No migration.
- **Two Cypher subqueries used the `CALL { ... }` form Neo4j 5.23 deprecated:** the module LintViolation selector of the entity prune (`writer_neo4j`) and the `find_deprecated_usage` scan (`src/mcp/tools/spec.py`) opened a `CALL` subquery without a variable scope clause, so the server answered each with a `FeatureDeprecationWarning` (659 logged lines, one per module, in the `odoo_20` `--full` re-index of 2026-10-22; one per `find_deprecated_usage` call in the MCP log), and a Neo4j release that drops the form would fail both queries. Both now write `CALL () { ... }`, as do the three batched phases of `ops/correct_node_owning_profile.cypher`; results are unchanged. New `tests/test_cypher_call_scope.py` (no DB) fails on any bare `CALL {` body under `src/` or `ops/`.
- **A mixin parent declared later in the same module lost its INHERITS edge:** `_write_parse_result` resolved each model's parents right after writing that model, but `result.models` follows source-file order, so a child in `models/provider.py` was written before its same-module parent in `models/request_log_mixin.py`, got an `__unresolved__` placeholder, and the version GC then deleted the edge (prod: viin.ai.provider -> viin.ai.request.log.mixin 17.0, viin.iot.device -> viin.iot.device.consumer 18.0, l10n_sa / l10n_ph_invoice / microsoft_outlook at 20.0). The writer now writes every Model node of the module first, then INHERITS / DELEGATES_TO, then Fields, then Methods; this also binds a method's USES_FIELD / DEPENDS_ON_FIELD to a field another class of the same module declares in a later file.
- **A parent written by a later repo or module was lost to the placeholder GC:** new `Neo4jWriter.relink_unresolved_placeholders(version)`, run by the lifecycle reconcile right before `gc_unresolved_placeholders`, moves every INHERITS / DELEGATES_TO placeholder edge onto the now-indexed Model (same prefer-definition ranking as the writer), keeping `order`, `via_field` and the child's run stamp so the entity prune treats it as the child's own parse output; idempotent, version-scoped, no profile stamping. When it fails the GC is skipped for that run (`errors.relink_unresolved_placeholders` in the reconcile report) instead of deleting the edges.
- **`_inherit` given as a tuple was ignored:** `_inherit = 'x',` and `_inherit = ('a', 'b')` parsed as no parent (to_hr_employee_advance employee.advance.line 17.0). The AST and the text-regex (era1) parsers both accept tuples now.
- **`_name` / `_inherit` given as a constant dropped the model:** `_name = INTROSPECT_SERVICE` (viin_ai 17.0) lost the model and all its methods; `_inherit = _name` (Odoo `website` ir.module.module, v9-v18) lost the self-extension. New `parser_python_consts` resolves, without executing anything, a name bound earlier in the class body, at module level of the same file before the class, or imported from another file of the same addon (relative imports, `from . import`, `odoo.addons.<addon>`, aliases, re-exports; bounded and cycle-safe). Anything else keeps the old literal-only behaviour with a DEBUG log naming the file.
- **A QWeb extender naming a record-form QWeb view by its record id was unresolved:** `<record id="default_faq" model="ir.ui.view">` with key `website_forum.faq_accordion` is keyed by its key, while `inherit_id ref="website_forum.default_faq"` names the record xmlid. The record xmlid is now stored as `QWebTmpl.record_xmlid` (new index `(record_xmlid, odoo_version)`), and EXTENDS_TMPL, USES_TEMPLATE and the placeholder relink also match it. The `_parse_qweb_record` docstring no longer claims the key is what extenders inherit by.
- **Nightly reindex exited 3 every night since 2026-10-17 and served ghosts (ADR-0057).** The
  per-repo entity prune (ADR-0056 B14) held any module losing more than 50% (and at least 20)
  of its nodes or relationships until an operator ran `--allow-mass-retire`, and re-parsed and
  held it again every night. A parse is no evidence of a deletion: `viin_ai@17.0` lost the
  live model `viin.ai.ui.introspect` (its `_name` became a constant, which the parser could
  not read before `parser_python_consts` above), which the prescribed bypass would have
  deleted. The prune now asks a source oracle
  (`src/indexer/prune_evidence.py`): each stale node / relationship is judged against the
  module's files at the git HEAD tree (`git ls-tree` + `cat-file`, not the parsers) - what git
  proves gone is deleted with its embeddings whatever the count (partial prune per module);
  what the source still defines is kept as a parser gap, recorded on the Module node,
  reported by `lifecycle-audit` and re-evaluated only when the module tree or the indexer code
  changes. No threshold, no approval, no exit 3, no `needs_rewrite` loop for it.
- **The source oracle never proves a model gone behind an identity it cannot evaluate.** A
  class whose `_name` / `_inherit` is a constant imported from another addon, a call, an
  f-string or an attribute never spells its model in the module, so the text rule would
  have called the model, its members and its INHERITS / DELEGATES_TO edges gone. The oracle
  now evaluates each class identity statically with its own AST pass (literals, tuples,
  names bound in the class, the file or another file of the same addon); while any class of
  the module is unevaluable, no Model node and no inheritance edge of it is proven gone. A
  Python 2 file is scanned for a non-literal meta assignment by text instead.
- **Fields and methods are judged inside their class.** A field / method is present only
  when it is declared in the body of a class whose models (evaluated `_name` / `_inherit`,
  widened through local Python bases and subclasses) include the node's model, or of a class
  of unknown identity; files Python 3 cannot parse keep the text rule. A field moved to
  another model of the same module is no longer kept on the first one
  (`viin_freight_mixed_container_patch1@17.0` `package_type_id`, `viin_ai@17.0`
  `_get_sensitive_header_keys` moved to the request-log mixin), and a declaration left only in
  a comment of a parseable file no longer keeps it.
- **Every lifecycle deletion is decided by git, nobody approves (ADR-0057 phase 2).** The
  repo-level gate G-B held a drop of more than half of a repo's modules (at least 20), every
  total wipe, a mass orphan sweep, a mass orphan-embedding delete and a mass shared-module
  prune until an operator ran `--allow-mass-retire`. Now: a module the scan lost is retired
  when its manifest is gone from the raw HEAD tree of the trusted checkout
  (`git_utils.head_tree_module_names`: object database, no version dispatch, submodules at
  their recorded commit), whatever the count; one whose manifest git still tracks is kept and
  reported (`lifecycle-audit` `unproven_drops`), never an exit 3. A total wipe is retired only
  when the HEAD the ledger last reflected is an ancestor of HEAD; otherwise `total_wipe` holds
  it and exits 3 (force-push, branch swap, wrong clone). The orphan sweep and the
  orphan-embedding sweep remove what no checkout of the owning profile still ships (the
  embedding sweep also needs a graph that has a Module node for every present module, else
  `embedding_sweep:graph_unhealthy`, exit 3); what a checkout still ships is kept and
  reported. The shared-module prune judges every candidate with the source oracle against
  each owner's HEAD copy, deletes what every copy proves gone and keeps the rest as a parser
  gap with its embeddings; it is re-evaluated only when an owner's parse record or the
  indexer code changes (the nightly re-hold loop is gone).
- **A repo whose first clone failed is cloned by the next index run (#383 item 2).** Repo 388
  (themes.git 19.0) was registered before its branch existed; from 2026-08-07 to 09-25 every
  nightly run raised `FileNotFoundError` for it before the pre-scan fetch, logged a traceback
  and exited 1, and nothing retried the clone. `_index_repo` now clones a repo without a
  checkout whose `clone_status` is `manual` / `pending` / `error` once per run through the
  cloner's own core (new leaf `src/clone_ops.py`: same per-repo advisory lock, SSH key /
  FERNET handling, pinned `known_hosts`, `StrictHostKeyChecking=yes`, `clone_status`
  lifecycle), then indexes it. A repo that still has none is one WARNING line,
  `lifecycle_attention`, `unavailable_repos` in the run summary and exit 3 (no traceback);
  the other repos are indexed. `--no-fetch` never clones; a `cloned` row whose directory
  vanished is reported, not re-cloned.
- **A QWeb edge to a record-form view is judged by the record id the extender names:**
  `module_stale_children` reads back the end node's `record_xmlid`, so a stale EXTENDS_TMPL /
  USES_TEMPLATE edge whose source still says `inherit_id ref="<record id>"` is kept.
- **Test-node GC deleted test nodes without their embeddings, and inflated the prune census.**
  The file-level GC now leaves the modules the oracle-gated prune judged (and degraded ones)
  alone; their test nodes leave with their `test_class` / `test_method` rows
  (`viin_freight_mixed_container_patch1@17.0` had 101 ghost rows served by
  `find_test_examples`).
- **`osm-alert@.service` now mails the admins (#383 item 1):** the hook only printed a journal line, so from 2026-08-25 to 2026-09-25 the nightly reindex failed 32 nights out of 32 unnoticed (and a DNS failure made the 2026-10-18/19 runs no-ops). It now runs `python -m src.ops.alert_notify --unit %i` as `odoo-semantic` and mails every active Web UI admin with an email (`webui_users.is_admin AND is_active`, read from PostgreSQL at send time) through the Web UI's SES `SMTP_*` settings: unit, host, exit status and its meaning, the `Lifecycle needs attention` block when this run wrote one, the last 60 lines of this run's output (its `append:` log file, else its journal) and a runbook pointer, with passwords, DSN credentials, tokens, API keys and private keys redacted. Database down: the last known admin list (`/var/lib/osm-alert/admins.json`, refreshed on every successful read) plus `OSM_ALERT_FALLBACK_TO`; no recipient at all is logged loudly. The same alert (unit, exit status, attention block) is mailed once per `OSM_ALERT_REPEAT_HOURS` (20, see the Alerts entry below), at most `OSM_ALERT_MAX_PER_HOUR` (6) mails an hour; a failed delivery logs `DELIVERY_FAILED` and the hook always exits 0. The reindex and lifecycle-audit units write an `osm-run-start ... invocation=<id>` line first so only this run's lines count. `OnFailure=` is spelled `osm-alert@%n` everywhere (the offsite-sync template used `osm-alert@%n.service`), and `make check-systemd-overrides` now audits `osm-alert@.service` (it also no longer aborts on an installed unit without `User=`). SMTP delivery moved to the leaf `src/mailer.py`, shared by the Web UI mails (the admin-issued password reset mail included) and the hook. The alert is one mail with every admin in `Bcc` (`To: undisclosed-recipients:;`): no admin sees the other admins' addresses; `src.mailer.send` builds the SMTP envelope from To / Cc / Bcc and logs the recipient count, not the addresses.
- **The indexer CLI honours the admin-tuned embedder read timeout (#383 item 3):** `index-repo` and `reembed-stubs` built the embedder before the PostgreSQL pool existed, so `embedding.timeout_read_seconds` (resolved once, when the embedder is built) fell back to the constant on every CLI run and each run logged `overlay-only resolve failed: PostgreSQL pool is not initialized`. The pool is now opened first.
- **Exact process identity for Web UI index jobs (#383 item 4):** the indexer child (index-repo, index-core, seed-patterns) writes its own `proc_start_ticks` (`/proc/self/stat` field 22) and `boot_id` with its `running` report, and `job_registry.job_staleness` compares them for equality: a wall-clock step no longer expires a live job, and a pid reused seconds after the job started is caught. Legacy rows (either column NULL) keep the 120 s heuristic. Code running before the migration still records `running` (the update retries without the two columns). A non-admin's repo listing no longer carries the attached job's `pid` (nor the new columns), matching `/api/jobs/{id}/status`.
- **A `profile_name` filter now covers the profile's parent profiles (#385):** `profile_name=viindoo_internal_17` answered "not indexed" for every module of its parent `standard_viindoo_17` (tvtmaaddons, erponline-enterprise, ...), although `profile_inspect` counted them. The filter (and the session pin) now resolves the declared ancestor chain, keeping an ancestor only when the key can already read it (own or shared); another tenant's private parent is never reached through the link. Same scope in Neo4j, pgvector and the RLS GUC (the pgvector list used to drop the shared base under a filter). `profile_inspect` "with ancestors" counts equal what the filter returns. Tool docs no longer say "no ancestor-chain expansion".
- **"Not indexed" under a profile filter says why:** it names the in-scope profile that does hold the module ("outside profile P and its ancestor profiles"), and counts ancestors this key cannot see without naming them.
- **Resource cache:** an `odoo://` body rendered under a session profile pin is cached per pin, so another session of the same tenant never receives it.
- The module-level test-node GC no longer deletes (graph-only, without their embedding
  rows) the tests of a module an unproven drop keeps (`_test_gc_live_names`); the file-level
  exclusion and the prune report are keyed by `(version, name)`.
- A module whose manifest sits at the repo root is judged by the source oracle (git rejected
  the empty pathspec, so its ghosts were kept for ever as an "unavailable" parser gap), also
  for a shared module's root-copy owner.
- A stale TestClass / TestMethod beside a live same-name twin is deleted only when its own
  file no longer defines it (one module may hold two same-name test classes in two files).
- A relationship the writer re-pointed to another same-identity node (INHERITS /
  DELEGATES_TO / REPORTS_ON Model, PATCHES OWLComp, USES_CORE_SYMBOL) is superseded instead
  of kept beside the new one for ever (`module_stale_children` `twin`); a USES_CORE_SYMBOL
  edge to a CoreSymbol no longer `deprecated` too.
- The shared-module prune treats an owner whose checkout HEAD is not its
  `presence_head_sha` as unavailable (keeps) and re-judges once it is trusted; a class-body
  name also bound outside the class counts both values; `prune_code_token` covers the
  version dispatch, xmlid qualification, framework bases, scanner and curated
  `tools_symbols_*` / `lint_rules_*` data; binary formats are not loaded and a text blob
  over 32 MiB keeps everything instead of being skipped.
- The parser no longer indexes a class without `_name` under its SECOND parent when
  `_inherit[0]` is an unresolvable constant.
- The nightly clone retry never replaces an operator's checkout: a `manual` row is cloned
  only at the clone directory OSM manages (else `unavailable_repos`); a clone-directory lock
  serializes repos whose URLs share a slug, and a directory holding another origin is never
  refreshed or indexed for a repo.
- A pre-scan fetch failure is no longer silent: one failure is a WARNING plus a
  `lifecycle_attention` line; the same repo failing two runs in a row (`stale_repos`), every
  fetch of a run failing (`outages: fetch_outage`) or the embedder returning no vector all
  run (`outages: embedder_down`) exits 3 so the admins are mailed.
- `ops/backfill_successors.py --limit` pages by ledger id with `--after-id` (rows without
  git evidence starved the rows after them); `ops/backfill_auto_install.py` docstring no
  longer claims an incremental run rewrites a shared module's value.
- A module moved from a repo that nested it at another path (`addons/<m>` there, `<m>`
  here) no longer keeps its old copy's file-keyed children (Stylesheet, JsTestSuite,
  JSPatch, LintViolation, test-class twins) for ever as a parser gap beside the new copy,
  with their embedding rows (a regression against ADR-0056 D9): a path that maps into no
  directory of the module is gone when git proves the repo's HEAD has nothing there and no
  submodule sits above it (`ModuleSource.foreign_path_absent`, ADR-0057 R8). The old
  copy's LintViolations, selected by file prefix, were never even candidates; the prune
  selector now also picks a violation of one of the module's own Views whose path has a
  `<m>/` directory segment (bounded by the view_xmlid index).
- Shared AssetBundle nodes follow their live contributors: after a contributor is
  retired, moved to another profile or merged away, the reconcile resets the bundle's
  `profile` to the union of the contributing Modules' profiles and its `module` to a
  module that still contributes (`reconcile_asset_bundle_owners`, after the orphan-bundle
  GC; ADR-0057 R9). No MCP tool or resource reads AssetBundle, so the departed profile
  was stale provenance, not a visible leak.
- Merge / move scenarios covered end to end (`tests/test_module_merge_move_pipeline.py`):
  moves between repos of one and of two profiles in either order and with `index_all`,
  a target not synced yet, a target that ships the module `installable: False`, a move
  inside a repo, N:1 merges in one repo and across repos, a dropped fork, a re-pointed repo.
- **Admin lifecycle page audit timeout kills the whole audit:** the child runs in its own session; a timeout or cancel now `killpg`s its process group, so its git subprocesses do not keep running. One audit per Web UI process is one per deployment (the Web UI is a single uvicorn process); documented.
- **`apply-preset` names the real cause of a refusal:** a missing tenant, `--tenant` with a preset `shared: true`, or a visibility violation now point at the tenant / shared choice instead of "Use a different name".
- **Migrations 0004 / 0006 (and their rollbacks) fail fast behind a lock holder:** `SET LOCAL lock_timeout = '5s'` and `statement_timeout = '60s'` before the ALTER, so an idle-in-transaction connection cannot make the migration wait forever while queueing every `indexer_jobs` / `module_presence` query behind it; re-run `python -m src.db.migrate`.
- **Alerts:** the osm-alert repeat window defaults to 20h, so a failure that persists every night mails every night (a 24h window equal to the timer period skipped nights). With no lifecycle attention block, the dedupe key includes the normalized last error line, so a new cause with the same exit status mails at once. An `ExecStartPre=` failure (no `$MONITOR_EXIT_STATUS`) is reported from `systemctl show -p ExecStartPre`, e.g. "exit 124 (ExecStartPre) - pre-flight timed out: PostgreSQL not ready within 60s", not "exit unknown". Alerts held by the hourly cap are recorded and listed in the next mail instead of being dropped. The state lock is held only to decide and reserve, with a bounded wait; the SMTP send has a 45s hard deadline; `osm-alert@.service` `TimeoutStartSec` 120 -> 180. Log excerpts are redacted before truncation, with new rules for `NEO4J_AUTH`, GitHub tokens, bare Fernet keys, base64 key material and key blocks cut by the window. The last known admin list is ignored after `OSM_ALERT_ADMIN_CACHE_MAX_DAYS` (7); the nightly reindex refreshes it (`alert_notify --refresh-admins`). Known limit, documented: docker.service failing to start does not trigger `OnFailure=` of the reindex / audit units (optional docker drop-in).
- **Resync workflows refuse a non-default ref:** `cli-flags-resync.yml` and `module-renames-resync.yml` skip a `workflow_dispatch` from any ref but the default branch and always check out the default branch.
- **Install sets follow Odoo more closely:** on Odoo 18+ the `countries` gate of `button_install` applies - a country-gated module is no longer reported as auto-installed on a fresh database but listed on a separate "Country-conditional" line (installing `account` on 18.0: 173 reported modules -> 21). v13/v14 no longer treat `active` as `auto_install`; a trigger list that is not a subset of depends makes the module not auto-installable. Nothing is installed or listed through a module outside the caller's scope (auto-install closure and the module_inspect dependency walk). The auto-install part of `module_inspect(dependencies)` / `impact_analysis` shows one degraded line on a query timeout and keeps the rest; one BFS per round; the fresh-database baseline is cached 120s per version and scope. A caveat with a `profile_name=` hint appears when the install set spans several profiles; the module_inspect auto-installed list is capped at 20 with "... and N more".
- **Lifecycle successors:** a git merge successor needs at least 3 moved files as well as half of the files; the cross-version chain label covers every hop ("Replaced by" for a mixed rename / merge chain).
- **Nightly smoke registers its Odoo 8 profile again:** `nightly-smoke.yml` called `add-profile odoo8 --version 8.0` with no owner, which the fail-closed profile tenant change refuses, so the v8 ManifestFinder / era1 parser smoke stopped at registration three nights running (#393, #394, #395). The workflow passes `--shared`; the `add-profile` examples in `docs/deploy.md`, `CONTRIBUTING.md` and `TASKS.md` and the hint printed by an empty `python -m src.manager list` state an owner too, and a no-DB test fails on any documented `add-profile` command without `--tenant`, `--shared` or `--parent` (docs, workflows, scripts, and the string literals of `src/`).
- **Stopping a multi-worker index run is prompt:** `systemctl stop odoo-semantic-reindex` (`index-repo --all --profile-workers 2`), or any run with `--max-workers` above 1, now ends within about 15 seconds with exit code 1. Before, SIGTERM only reached the main thread and the run waited for every worker to finish its profile, embed requests to a slow embedder included, until systemd killed it after 90 seconds (2026-10-24). Workers now stop at their next checkpoint (no new embed request, retry, module or repo; queued profiles are dropped; the pattern auto-reseed's embeds inside an index run stop too), and a worker still stuck in an HTTP read after the 15-second grace is abandoned; its transactions roll back when the process exits. The profile advisory lock of a stopped run is kept, with its connection, until the process exits, so no second run of the profile can start while an abandoned worker may still write. Single-profile runs stop as before. The reindex unit sets `TimeoutStopSec=60`.
- **An unchanged chunk is not re-embedded:** a re-written module reuses the stored vector of every chunk whose text, module, version and profile match a stored row with the same embedding model and dimension, so `--full`, a head_sha reset and a `needs_rewrite` rewrite cost no embed calls for unchanged code. On 2026-10-24, 90-99.8% of the rows a propagation-triggered re-index re-embedded came from files git shows unchanged. The reused chunks are counted: per repo in the `Indexer run:` line, per run as `embeddings_reused` in the `Done:` summary of the nightly log. `index-repo --no-embed-reuse` sends every chunk of the written modules to the embedder again (embedder numerics changed under the same model tag, suspect vectors, texts truncated before `num_ctx` grew; add `--full` for every module); the Web UI "reset embed" button passes it, as it promises a re-embed. Because unchanged chunks are no longer sent, a quiet night may send only the one chunk a healthy embedder keeps refusing. A run whose sent chunks ALL belong to modules re-written only as a retry (`needs_rewrite`, bootstrap) and fit in one batch (`EMBEDDER_MAX_BATCH`), and got no vector, probes the embedder once at its end (`embed_short`, the 30s query read timeout: about 96s on an embedder that accepts and never answers, 216s at most) and is no outage when it answers; the refused chunks stay reported per module and retried. Any other run that sent chunks and got no vector is `outages: embedder_down` (exit 3, alert) without a probe: an embedder that fails every batch all night can still answer one short text, and the changed code it never embedded must not pass silently. Deliberate trade-off: a changed or self-healed module whose only new chunk a healthy embedder refuses is `embedder_down` that night and clears the next night, when it is a retry.
- **Cross-repo dependency propagation flags modules, not repos:** a changed module now marks its dependent modules in other repos (direct and transitive `DEPENDS_ON` closure) `needs_rewrite` in the lifecycle ledger instead of NULLing each dependent repo's head_sha, which re-indexed every module of that repo (one changed `to_git` module sent all 37 saas-infrastructure 17.0 modules through a full re-embed) and missed transitive dependents in a third repo. Repos without ledger rows keep the head_sha reset. Only the modules whose graph the run can have changed seed it (git-diff changes, degraded modules whose failing files changed, re-evaluated parser gaps, `no_node` / `path_drift` self-heal); a module re-written only because it was flagged `needs_rewrite` (a dependent, an embedding or prune retry), bootstrapped or `repo_drift`-healed does not, so repos depending on each other no longer flag each other every night. Every run mode propagates what it changed: the incremental diff, the sync path's one-shot seeds (an unchanged HEAD used to never propagate them), and a full run's changes since its baseline (`repos.head_sha`, else the ledger's `presence_head_sha`, which a head_sha reset leaves in place; a first index into the ledger seeds every module, a full run without baseline whose lifecycle is off (no ledger, no registered branch, no git HEAD) seeds none, so such repos cannot bounce full re-indexes between them); full runs used to never propagate. The propagation runs before the repo's ledger commit and head_sha advance, so a stop or a Neo4j error in between no longer loses it. A head_sha reset fallback (no ledger rows, no ledger, a failed flag write) covers the repos of every dependent, transitive ones included. A failed dependency walk resets the direct dependents' repos at once and leaves the propagation not recorded; so does any failed ledger or reset write. Not recorded: the repo keeps its head_sha and its ledger presence head (not advanced, not deferred to the reconcile; a name the reconcile retires is still stamped with the HEAD the run observed), a `lifecycle_attention` line marks it with the kept head_sha, and stderr gets a `propagation_unrecorded` line (exit 0). The mark is stored at once, so a failing ledger commit or a stop does not lose it, and an unavailable checkout or the unchanged skip keep it; it carries the seed's one-shot names (`[reseed: ...]`, or `all` past 50), since the kept heads reproduce the git part. The next run reads it back, is never skipped and re-seeds exactly those names, so the retry works in every run mode; when it fails again it is `stale_propagation` (exit 3, alert, printed once), named after the original failure. The repo is never reported failed for it. Without a ledger the attention is only logged (no mark, no exit 3); the kept head_sha still repeats an incremental diff. A walk that keeps failing costs a growing re-parse and a nightly full re-index of the repos of the seed's direct dependents (of every present module after an `all` mark) until fixed, with the alert from the second night. `lifecycle-audit` shows a pending retry and its weight per repo (`propagation_retry`). Two ledger holes are closed by migration 0007: a run now clears only the `needs_rewrite` flags set before it read them (every writer stamps the new `module_presence.needs_rewrite_at` with the PostgreSQL clock; a run that has flags reads them under the version ledger lock, a run without flags takes no lock for the read), so a flag another repo's propagation sets during the run is no longer cleared with the old one; and a dependent module that has no ledger row yet when another repo walks (its repo wrote it to the graph, its ledger commit is still to come) gets an entry per repo in the new `module_presence_pending_rewrite`, written in the same transaction and lock hold as the direct flags, which that repo's ledger commit turns into a flag (when the entry is newer than its flag read or the module was not re-written) and deletes. Until 0007 is applied the indexer behaves as before, with one WARNING per repo run. The propagation is logged at WARNING, so it shows in the nightly log (ADR-0007 W14 note 3).
- **`entity_lookup(kind='view')` and `odoo://{version}/view/{xmlid}` find QWeb templates:** both answered "not found" for every QWeb template (`website.layout`, `website_forum.default_faq`) because they searched form/list views only. They now find `<template>` elements and `<record model="ir.ui.view">` QWeb views, by record xmlid (`website_forum.default_faq`) or website key (`website_forum.faq_accordion`), with the template's base, the templates that extend it and the reports that render it.
- **The nightly backup and reindex never overlap:** Neo4j is exported online, so a backup taken while the run writes leaves a bundle whose graph and PostgreSQL disagree. `odoo-semantic-reindex.service` is ordered `After=odoo-semantic-backup.service`, so a backup start job queued or running at 00:00 (a slow night, a retry already under way) finishes before the run writes; `odoo-semantic-backup.service` sets `TimeoutStartSec=1h` so a hung export cannot hold the run back without limit. `After=` does not cover the 30-second `RestartSec` gap after a failed backup attempt (no job exists then, so the reindex starts), nor an index run started from the Web UI (a plain process): the backup's new `ExecCondition=` refuses any attempt while `odoo-semantic-reindex.service` is activating, active, reloading or deactivating, or while a process of the unit's user runs `python -m src.indexer` index-repo / index-core / reembed-stubs / seed-patterns (`pgrep`). It fails closed: when `systemctl` or `pgrep` fails the attempt is refused too. The refusal is a failure (exit 255), not a silent skip: the journal says why and `OnFailure=` mails the admins. After the retries the unit is `start-limit-hit` (3 starts in 30 min), so once the index run ended: `sudo systemctl reset-failed odoo-semantic-backup.service`, then `sudo systemctl start odoo-semantic-backup.service` (`docs/deploy/backup-runbook.md`).
- **The nightly reindex log survives logrotate:** the reindex now starts at 00:00, inside logrotate's daily window, and its unit opens the log once (`StandardOutput=append:`). The rename-and-compress rotation left the run writing to a deleted file: on 2026-10-25 every line after the 00:37 rotation was lost, and `osm-alert@`, which reads the lines after the run-start marker in that path, would have mailed an empty tail for a failed run. `docs/deploy/logrotate.d/odoo-semantic` now uses `copytruncate` and `delaycompress`.

### Changed

- **Admin "Jobs & Operations" page (#410):** jobs come first (running and queued on top, in a list bounded to the viewport), a health strip shows Postgres, Neo4j, MCP and mounts with a working re-check, migrations and the FERNET key section are collapsed, Restore asks for confirmation, and the "Apply Preset" card is removed (the CLI command stays).
- Nightly schedule: the reindex timer fires at 00:00 instead of 03:30 and the backup timer at
  23:30 instead of 03:00. A run mostly waits on the GPU embedder (1.5-5.5 h observed in
  2026-10), which shares its GPU with daytime workloads that take priority, so it now ends
  before working hours; the backup stays a clean restore point taken just before the run
  (Neo4j is exported online, so a backup during the run could catch graph and Postgres out
  of step).
- `lifecycle-audit`: `parser_gaps` and `unproven_drops` are informational (kept data by owner
  decision): still counted in `findings` and listed, named in the new top-level
  `informational_findings`, but they no longer set `has_findings` and never make
  `--fail-on-findings` exit 4 (the weekly timer mailed every week about data kept correctly).
  Schema id unchanged (`/5`, not yet released).

- `lifecycle-audit` JSON schema `osm.lifecycle-audit/3` -> `osm.lifecycle-audit/5` (the
  intermediate `/4` of ADR-0057 phase 1 was never released):
  - finding and repo key `held_prunes` renamed `parser_gaps` (rows: `kept`, `total`,
    `rels_kept`, `rels_total`, `sample`, `reason`, `reevaluated_next_run`);
  - ADR-0057 phase 2: new finding and repo key `unproven_drops`; version keys
    `orphan_modules[].kept_because`, `child_orphans_kept`, `embedding_orphans_kept` (counted in
    `orphan_modules` / `child_orphans` / `embedding_orphans`); `embedding_orphans_held` now
    means a graph missing Module nodes; `shared_prunes[].outcome` is `would_prune` or
    `partial` (`held` is gone).
  Every other /3 key is kept.
- `--allow-mass-retire` is an emergency bypass only: no deletion needs it any more. It also
  deletes what git cannot prove gone and lifts a held total wipe / embedding sweep; it never
  affects G-A nor the entity prune of a module one repo ships. CLI help, deploy.md s3.6, the
  module-lifecycle runbook and the reindex unit comment say so.
- Exit 3 now also covers a repo with no checkout the run could clone (`unavailable_repos`),
  a graph that lost Module nodes of present modules (`embedding_sweep:graph_unhealthy`), the
  same repo's pre-scan fetch failing two runs in a row (`stale_repos`), the fetch failing for
  every repo of the run (`outages: fetch_outage`) and the embedder down all run (`outages:
  embedder_down`); it no longer covers a mass drop, a mass orphan sweep, a shared-module mass
  prune, a parser gap or an unproven drop.
- The per-repo git lock (`_repo_lock_id` / `_repo_git_lock`) moved to `src/clone_ops.py`
  (re-exported by `src.indexer.pipeline`); contention raises `RepoGitLockBusy`, a
  `RuntimeError`. A cloner that finds the lock held exits 1 without overwriting the holder's
  `clone_status`.
- Writer API: `module_stale_children(written_before=)` (shared-module cutoff mode);
  `writer_pgvector.shared_module_stale_embeddings(also_keep=)`;
  `ModulePresenceStore.repo_sync_state` rows carry `repo_branch` and `profile_version`.
- Writer API: `module_stale_children`, `prune_module_children(only_ids=, only_rel_ids=)`,
  `record_module_parser_gap` / `clear_module_parser_gap` / `parser_gap_modules` replace the
  soft-gate hold records (a legacy `prune_held_*` record is cleared by the next prune).
- The admin-issued password reset mail (`POST /api/admin/users/{id}/reset-password-link`)
  is sent by `src.mailer` like every other OSM mail: with `SMTP_FROM` unset its sender is the
  mailer default instead of `SMTP_USER` (an SES access key id, not an address).
- **Admin repos page:** the Add Profile form asks parent -> Odoo version (dropdown, locked to the parent's) -> owner (tenant select, inherited and locked under a private parent; "Shared" needs a confirm) -> name -> description. Profiles show a Shared / Private badge in the list and the tree, and a warning when a shared profile sits under a private ancestor. Picking a profile in the Add Repository form selects its version and branch. The tenants page lists a tenant's repos read-only (they follow their profile) and "Make shared" asks for confirmation.
- **`GET /api/versions` reads the profile registry** (distinct `profiles.odoo_version`, tenant-scoped like the profile list) instead of the Bootstrap-CSS reference file, so 20.0 is offered as soon as `odoo_20` exists and new repos no longer default to branch 19.0. The /bootstrap page derives its "vX to vY" range from its own table.

### Security

- **Profiles can no longer be created shared by omission:** `POST /api/repos/profiles`, `RepoStore.add_profile` and `python -m src.manager add-profile` take the tenant from a private parent, else require `tenant_id` (CLI `--tenant`), or an explicit `shared=true` (CLI `--shared`); omitting both is refused (422 / exit 1). Name and version are validated with the CLI format everywhere (`validate_profile_identity`). `apply-preset` takes the same `--tenant` / `--shared`.
- **One visibility invariant on every write path:** a profile is never more visible than its parent. Re-parenting, tenant changes (`PATCH /api/profiles/{id}/tenant`: `null` needs `confirm_shared=true`; parent and children are checked) and repos (`repos.tenant_id` follows its profile: inherited on add, moved with the profile, `PATCH /api/repos/{id}/tenant` only re-syncs) all go through `RepoStore`. `AuthStore.assign_profile_tenant` / `assign_repo_tenant` (bare UPDATEs) are removed.
- **Data repair (migration 0005):** shared profiles under a private ancestor take the nearest private ancestor's tenant; `standard_viindoo_20` (under the shared `odoo_20`) takes the tenant of the `standard_viindoo_<N>` family only by the owner's 2026-10-20 decision and only when that whole family belongs to ONE tenant (prod: Viindoo Technology JSC) - there is no generic name-based "versioned family" rule, so another customer's `erp_18` next to tenant X's `erp_16`/`erp_17` stays shared; repos left shared under a private profile take its tenant. A private profile under another tenant's private profile (`cross_tenant_chain`) aborts the migration with nothing applied. Every change is logged in `admin_audit_log` (`profile.tenant_backfill`, rule `nearest_private_ancestor` / `owner_decision` / `repo_follows_profile`); idempotent; rollback restores exactly the logged rows. Read-only check: `python -m src.manager profile-visibility-audit` (exit 1 on any violation).
- **Adding a repo cannot race a tenant change:** `POST /api/repos/repos` passes the tenant its write-scope check approved to `RepoStore.add_repo`, which re-reads the profile `FOR SHARE`; a profile moved to another tenant in between answers 409 and inserts nothing (before, the repo silently joined the new tenant's profile). `RepoStore.set_repo_tenant` runs check and update in one transaction with the profile row locked, so a concurrent `set_profile_tenant` can no longer leave the repo on the old tenant.
- **The MCP server sees profile tenant / parent changes within ~5 s (ADR-0034 T3 amendment):** `invalidate_allowed_profiles` only reached the Web UI process; the MCP process kept a moved profile in the old tenant's scope for up to 60 s (tools) and 300 s (`odoo://` resources). The MCP side now polls `RepoStore.scope_fingerprint()` (md5 over every profile's id, name, tenant, parent) at most every 5 s, drops its scope / shared / chain caches when it changed, and the resource cache key carries the epoch. Works for any writer (Web UI, CLI, migration, raw SQL).
- **Profile name / version checks no longer accept a trailing newline:** `PROFILE_NAME_RE`, `ODOO_VERSION_RE`, the admin lifecycle version check and the module-renames shapes anchor with `\Z` (`$` matched before a final `\n`, so `"foo\n"` could become a Neo4j `profile[]` value and an RLS GUC element).
- **Profile ancestor walk is bounded:** `RepoStore.get_ancestor_profile_names` (on the MCP hot path) stops at a cycle and after 16 hops and runs under a 2 s `statement_timeout`, logging a cut chain; the `_validate_parent` cycle walk terminates on cyclic data; `seed_master_data` pass 2 goes through the same cycle / version / visibility checks as every other parent write (skipped loudly otherwise).

### Deploy

- #403 (no migration): rebuild the site (`pnpm build`) and restart the Web UI. Job logs now land in `~/.local/share/odoo-semantic-mcp/job-logs/` of the service user (already in the shipped unit's `ReadWritePaths`); a custom `INDEXER_JOB_LOG_DIR` must be added to the unit's `ReadWritePaths`. Logs of jobs started before the upgrade stayed in the old private `/tmp` and are gone. API clients reading `last_job` from `/api/repos/profiles` must switch to `index_run` + the repo's own `status`/`error_msg`/`last_indexed_at`.
- Clone logs of clones started before the upgrade stayed in the old private `/tmp` and are gone; new ones are under the job-log directory (no unit change needed with the default `INDEXER_JOB_LOG_DIR`).
- Backup logs written before the upgrade stayed in the old private `/tmp` and are gone; new ones are under the job-log directory and outlive a Web UI restart (the backup job's in-memory status does not).
- Odoo 20.0 (migration 0008, data only): `python -m src.db.migrate`; then, in this order, `index-core --version 20.0 --source <clean odoo/odoo 20.0 clone>`, `index-repo --full` for every 20.0 profile (the profiles indexed before 20.0 CoreSymbols existed lack `USES_CORE_SYMBOL` edges, and the CachedModel models need the re-parse), then `ops/backfill_patterns.py` (syncs `patterns.json` into the `patterns` table the reseed reads; without it the reseed reports "Patterns unchanged") and `seed_patterns`. Re-run `index-core` for 8.0-19.0 too (signatures). Restart MCP :8002. docs/deploy.md section 3.4.1 (onboarding a new Odoo series).
- After `git pull` and BEFORE migrate, preview with `python -m src.manager profile-visibility-audit` (new in this release; a `cross_tenant_chain` row would abort 0005 - fix it first). Apply migrations 0004, 0005 and 0006 (`python -m src.db.migrate`; independent of each other; re-run on a lock timeout) before restarting the Web UI and the MCP server; rebuild the Astro site (`pnpm build`); the audit exits 0 after 0005. Back up the installed units (`cp -a <unit> <unit>.bak-<old-sha>`), then install the new `osm-alert@.service`, `odoo-semantic-reindex.service` and `odoo-semantic-lifecycle-audit.service` templates, optionally `/home/odoo-semantic/etc/alert.env` (`OSM_ALERT_FALLBACK_TO`), `daemon-reload`, then the smoke test `sudo systemctl start osm-alert@dummy.service` must deliver a mail (`docs/deploy/db-tier-operations.md` section Alert wiring). Every ops script runs as `odoo-semantic` from `/home/odoo-semantic/odoo-semantic-mcp` with `/home/odoo-semantic/.venv/odoo-semantic-mcp/bin/python` (`docs/deploy.md`).
- Entity prune (no migration of its own): the first nightly after the deploy re-parses the
  three held modules (`needs_rewrite`), prunes their git-proven ghosts (graph + embeddings)
  and exits 0. Measured read-only on the 2026-10-20 stale set (2399 nodes) with this
  release's parser and oracle: the parser re-produces the `viin.ai.ui.introspect` model and
  its 76 methods, every other stale node of `viin_ai_voice` (120) and
  `viin_freight_mixed_container_patch1` (65) is git-proven gone, and of `viin_ai` only one
  test method stays, listed under `parser_gaps`.
- Phase 2 (no migration): the first nightly after the deploy retires every module, orphan and
  orphan embedding group git proves gone, whatever its size, and re-judges every shared
  module once (the evaluated state now carries the indexer code digest). Run
  `lifecycle-audit --all --json` before and after to see what it removes (`would_retire`,
  `orphan_modules`, `embedding_orphans`, `shared_prunes`) and what it keeps
  (`unproven_drops`, `kept_because`, `parser_gaps`). A repo whose clone never succeeded is
  cloned by that run (needs FERNET_KEY for an SSH repo, as the pre-scan fetch already does).
- Merge successors (#380 item 3): apply migration 0006 with the others (until it is applied
  the indexer skips a merge successor with a WARNING, it never fails a retirement), then
  backfill the rows retired before this release: `ops/backfill_successors.py` (dry run;
  `--apply` to write; idempotent, `--limit` bounded). Read-only measurement on the prod
  clone `standard_viindoo_17/tvtmaaddons` (2026-10-20): all five of viin_ai_rag,
  viin_ai_agent, viin_ai_skill, viin_ai_search, viin_ai_memory resolve to "Merged into:
  viin_ai". Cross-version renames need nothing on deploy (data ships in the package).
- auto_install triggers (#380, no migration): after the MCP restart run `ops/backfill_auto_install.py --dry-run`, then without `--dry-run` (owner DSN; manifests only, minutes instead of a ~20 h `--full`; idempotent, `--version` / `--repo-id` to narrow). deploy.md section 3.6d.
- Nightly schedule: install the new `odoo-semantic-backup.timer` (23:30) and
  `odoo-semantic-reindex.timer` (00:00) templates, `daemon-reload`, restart both timers;
  `systemctl list-timers` shows the new NEXT times. Do it while no reindex runs.
- Resync workflows (#380 items 2 and 6): `cli-flags-resync.yml` and `module-renames-resync.yml` open their drift pull request with the workflow `GITHUB_TOKEN`; enable the repository setting "Allow GitHub Actions to create and approve pull requests" (otherwise each falls back to opening one issue). Nothing to deploy on the server.
- Incomplete-embedding retry (no migration, no restart beyond the nightly picking up the new code): the first nightly after the deploy flags the modules whose embed is incomplete in THAT run; modules left incomplete by earlier runs are not detected retroactively (no record of them exists) - a `reembed-stubs` run catches the ones with zero rows, `index-repo --full` the rest.
- Post-#392 follow-ups (migration 0007), outside the backup and reindex window (not between 23:30 and the end of the nightly run): back up Postgres, `git pull`, then `sudo -u odoo-semantic -H /home/odoo-semantic/.venv/odoo-semantic-mcp/bin/python -m src.db.migrate` (owner role; `ADD COLUMN IF NOT EXISTS`, a backfill of the flagged rows and a new owner-only table, no grant change; it gives up after a 5 s `lock_timeout` behind an idle-in-transaction holder: re-run the same command). Code pulled before the migrate works as before with one WARNING, so the order only decides when the fix starts. Then install the `odoo-semantic-reindex.service` and `odoo-semantic-backup.service` templates, `daemon-reload` (no restart needed: both are oneshots run by their timers), and restart MCP :8002 for the QWeb template lookup and the Web UI :8003 for the "reset embed" button's `--no-embed-reuse`. The backup unit's guard runs `systemctl show` and `pgrep` (procps) as the service user; with either missing it refuses every backup (fail-closed), so check `command -v pgrep` before installing it. Expect one heavier nightly after this deploy: it changes indexer files the parser-gap fingerprint hashes (`prune_evidence.prune_code_token`, `pipeline_repo.py` among them), so every recorded parser gap is re-evaluated once and, since the sync path now propagates, the dependents of those modules in other repos are flagged `needs_rewrite` once. Looking a record-form QWeb view up by its record xmlid needs `QWebTmpl.record_xmlid`, written when its module is re-written: profiles re-indexed with `--full` since #391 have it, others get it as their modules are re-written. Install `docs/deploy/logrotate.d/odoo-semantic` to `/etc/logrotate.d/odoo-semantic` (copytruncate) and check it with `logrotate --debug`.

## [0.19.1] - 2026-09-25 - Web UI index jobs never stay queued; index-core runs from the Web UI; held embedding sweeps name their profile (#381)

Follow-ups from the round-2 review of #379, fixed before the 0.19.0 production deploy. No migration, no tool or resource change (31 tools, 9 resources).

### Fixed

- **The Web UI "index core" button indexed nothing (#381 F2):** `spawn_indexer_subcommand` always appends `--job-id`, which `index-core` did not declare, so the child died on argparse exit 2 and its job stayed `queued`. `index-core` now accepts `--job-id` and reports running / done / error like `index-repo`; the spawn helper checks the real parser and refuses (no job row, nothing spawned) a subcommand that cannot report its job. A spawn that fails after the job row exists (log file or `Popen` error) marks that job `error` with the reason instead of leaving it `queued`. The index-core and seed-patterns routes answer every failure to start (refusal or spawn error) with HTTP 500 `ok: false` and the reason; they used to answer 200 `ok: true, job_id: null` ("job tracking unavailable") for a run that never started. The repo index / reset-embed / index-all 500 bodies also carry `ok: false`. A contract test parses every subcommand `src/web_ui` spawns with `--job-id 1`.
- **A Web UI index job could stay `queued` forever (#381 F1):** a child that died before its first `running` report left a row with no pid, which the start-up sweep skipped and the reset route refused (prod: jobs 3, 4, 5). The Web UI now records the child's pid right after the spawn; `mark_dead_jobs` expires a `queued` job that never started (`started_at` NULL; any pid, since a recorded pid may be reused after a reboot or belong to another user) older than `INDEXER_JOB_QUEUED_TTL_SECONDS` (new, default 600s, env override; `docs/operations/timeouts.md`); `POST /api/jobs/{id}/reset` also accepts a `queued` job. The sweep, the reset route and the `is_alive` of `GET /api/jobs/{id}/status` now share one rule (`job_registry.job_staleness`), which also expires a `running` or `queued` job whose pid is alive but is not its process: the machine booted after the job started, or that process started after the job did (pid reused, including another user's; read from Linux `/proc` with a 120 s slack for wall-clock steps, a live pid is left alone where `/proc` cannot be read). Known limit: a forward clock step over 120 s while a job runs can mark that live job's row error; a step-immune check would need a new column, deliberately not added in a patch release. Such a job used to stay `running` forever and the reset route refused it as "still alive".
- **A SIGTERM-ed index run could leave its job `running` (#381 F6):** the handler wrote the error on the run's main connection, which may be inside a `_write_scope` transaction and is rolled back at exit. It now writes on a fresh autocommit connection (a plain `psycopg2.connect` with a 5s `connect_timeout`, so an unreachable database never holds the exit and the handler never bootstraps the pool); `index-core` installs the same handler when it tracks a job (`--job-id`); without one it keeps the default SIGTERM (exit 143) as before.
- **A held orphan-embedding sweep could exit 3 with nothing actionable (#381 F3):** gate G-B's attention went only to repos of the held profiles registered at the version, so leftover rows of a profile with no repo there named nothing. The attention text names the held profile(s), falls back to every repo of the version, and the exit-3 stderr adds `embedding_orphans_held: <v>: N group(s) of profile(s) ...` (gate id unchanged). Both name the one-shot to run, `index-repo --profile <p> --allow-mass-retire`, with `<p>` a profile that has a repo at that version (a run reconciles only its own repos' versions, so the held profile itself would delete nothing), and warn that the flag lifts every mass gate of that run; `docs/deploy.md` and the rollout runbook step 5 say the same.

### Changed

- **`writer_pgvector.orphan_embedding_keys` removed (#381 F7):** no caller in `src/`; its tests now assert on `embedding_groups`, the read the reconcile uses.

### Docs

- **Rollout runbook `module-lifecycle-cleanup.md` (#381 F4, F5):** the step 3 jq totals add `held_groups` / `held_rows` from `embedding_orphans_held`; the step 0b `sort | comm` check exports `LC_ALL=C` (under `en_US.UTF-8` `comm` aborts on unsorted input); step 4 recommends `OSM_SHARED_PARSE_BOOTSTRAP_PER_RUN=20` in the app `.env` (read by the reindex unit, `osm-fernet-run` and the Web UI) for the first week on a host whose GPU embedder is shared (code default unchanged).
- **systemd drift (#381):** the MCP template stays on `python -m src.mcp` (single-instance entry); an installed unit running `-m src.mcp.server` (legacy, loads `server.py` twice) or an astro unit whose `Documentation=` names the pre-rename repo is a stale body to replace with the shipped template (`install-runbook.md` section 2). Guard tests keep the templates on those values.

## [0.19.0] - 2026-09-24 - Module lifecycle ledger retires ghost modules on every run (#373, #378, ADR-0056); Web UI + test_class_inspect tenant-isolation fixes; curated data audit (issue #364, ADR-0055) + test_base_classes per-version fix (issue #362, ADR-0054)

### Security

- **`test_class_inspect` no longer shows other tenants' private subclasses (#373 H6):** the subclass, twin and method hops of `build_test_class_inspect_query` had no tenant predicate, so a scoped key saw the names and the count of other tenants' private subclasses. Every child hop now applies the ADR-0034 scope predicate (framework-origin TestHelpers stay public); the count is taken after scoping.
- **Tenant members no longer receive other tenants' data from the Web UI JSON (F30, F32, F33, W1):** `GET /api/dashboard/stats` (reachable by any signed-in user) listed every tenant's profiles and repos unredacted and returned global API-key / embedding counts; `GET /api/repos/profiles` returned raw `error_msg`, `clone_error_msg`, `last_job.error_msg` (server paths, other tenants' repo URLs, stack traces) and `local_path`. Both endpoints are now tenant-scoped; one redactor (`repos._redact_repo_rows`) nulls `local_path`, `clone_error_msg` and `lifecycle_attention` and maps `error_msg` to fixed categories for non-admins; the repo delete response no longer names blocking repos of other tenants or raw exception text. Admin output is unchanged.
- **`profile_inspect` no longer names a profile outside the key's scope:** the ancestor chain, the ancestor-count label, the coverage legend, `Children`, the `[inherited from X]` tags and the repo URLs of a private ancestor/child profile of another tenant were shown; they are now disclosed as "(+N ... not visible to this key)".
- **Lifecycle answers never disclose another tenant's repos or raw errors (T1):** the `check_module_exists` / `describe_module` "Indexed: No" block printed a pending retirement's `retire_blocked_by` word for word, which for an undecidable name lists the unsynced repos (basename + repo id) of any tenant that may ship it, and for a failed retirement carries the raw Neo4j/Postgres exception text. A scoped key now sees only the reason class (`gate: <gate ids>`, `no_retire`, `undecidable`, `error`, `skipped_recent`); an admin key still sees the full reason.
- **"Renamed to" never names a module outside the caller's scope (T2):** the successor recorded for a swept orphan from a manifest `old_technical_name` was looked up across every tenant, so tenant A could be told the name of tenant B's private module that declares A's old name. The lookup is scoped to the ledger row's profile, and the read side shows a recorded `old_technical_name` successor only when a module of that name is visible to the key.
- **Web UI repo delete no longer reports (or retires) another tenant's residue by basename (T3):** the "residue" of a removed repo (Module nodes the ledger never recorded) was matched by `Module.repo` basename alone, which collides across profiles (`odoo`); the delete summary (`residue_retired`, `residue_kept`) could name another tenant's modules. Residue is now only a node owned by a removed repo's profile (or, profile-less, carrying its `repo_id`).
- **Job error categories shown to tenants match whole phrases (F34):** `sanitize_job_error` matched bare substrings ("boom" -> resource limit, any path containing `ssh` -> repository access); categories are now anchored regexes of what the producers really write. Output is still never the raw text.

### Fixed

- **A failed repo no longer hides the lifecycle outcome of the healthy ones (PR #379 review):** when one repo of a profile failed to index (for example a registered repo whose clone directory is missing), `index-repo --all` dropped that profile's presence heads and tripped gates, so its healthy repos stayed unsynced and kept holding the orphan sweep, and their gates never reached stderr; a sequential `--all` run also exited 0/3 with a failed profile. The healthy repos are now reconciled, the `Lifecycle needs attention` lines are printed for a failed run too, and a failed repo or profile always exits 1 (`IndexRunError` carries the run summary). The module-less children a missing checkout holds version-wide are now named (attention on the unsynced repo, `lifecycle-audit` `child_orphans_deferred`, counted in `child_orphans`); the rollout runbook gains a pre-flight for registered repos without a checkout.
- **Orphan embeddings are deleted under the mass gate G-B (PR #379 review):** the orphan embedding sweep had no gate of its own. More than half (and at least 20) of a version's `(module, profile)` embedding groups (or any, when the ledger shows nothing present at the version) now holds the sweep (`embedding_sweep:<gate>`, exit 3, attention on the repos of the affected profiles, bypass only with `--allow-mass-retire`); `lifecycle-audit` predicts it (`embedding_orphans_held`, counted in `embedding_orphans`).
- **Runbooks verify applied migrations by exact id:** `ORDER BY migration_id DESC LIMIT 1` sorts text ids (`m9_*` after `m13_*` after `0NNN_*`) and never showed `0003_module_presence`.
- **Renamed, deleted and moved modules leave the index on the next normal run (#378):** `check_module_exists('test_pylint', '17.0')` answered "Yes" after tvtmaaddons renamed it to `test_viin_pylint` (`0240c6b77f`), and `viin_ai_rag`, `viin_ai_agent`, `viin_ai_skill`, `viin_ai_search`, `viin_ai_pulse_memory` were ghosts inflating `impact_analysis`. Root causes: only `gc_stale_modules` deleted modules and only under `--gc`, which no job passed; the incremental path could not see a vanished module; the delete removed the Module node only. Every `index-repo` run now reconciles a per-repo lifecycle ledger and retires the Module with its whole subtree and embeddings (ADR-0056). The pre-ledger ghosts are swept by the first plain run after the deploy.
- **`test_class_inspect` phantom `[?] ?` row and inflated counts (#373):** `collect(DISTINCT {..})` after an `OPTIONAL MATCH` produced a map of nulls for every class without subclasses. Lists are now built with one-hop subqueries, deduped by (module, name), ordered, capped with "... and N more" and closed per ADR-0023; `Inherits (direct):` replaces the misleading ` -> ` chain; `module=` / `file_path=` also narrow the TestHelper fallback; the setUpClass preview discloses its cap.
- **Fields, methods, views and relations a live module no longer defines leave the graph (G4):** a re-parsed module's children and relationships that the parse did not write are pruned (run token + `written_at` guard), with their embedding rows, unless the parse was degraded, the module is shared or an unsynced repo may ship it, or the mass-drop gate holds. A shared module loses what no owner's latest complete parse defines (F49).
- **A module stamped in the run's first millisecond was retired as stale (F52, data loss):** Cypher orders two DateTimes of the same instant by zone (`Z` vs `UTC`), so the `last_seen_at >= run_started_at` race guard said "older" for a same-millisecond stamp and a concurrently protected module could be deleted. Every guard now compares `epochMillis`.
- **Web UI repo/profile delete no longer retires modules other profiles ship (F1):** `delete_modules_scoped` deleted by `Module.repo` basename, and every CE clone has basename `odoo`, so deleting one profile's CE repo retired the CE modules of every profile at that version. Removal now goes through the ledger: modules another repo still ships keep their node with ownership reset; history survives the delete.
- **Embedding deletes worked only for a superuser/BYPASSRLS owner:** under FORCEd RLS a non-bypass owner role deleted 0 embedding rows silently (ghost embeddings survived every cleanup); deletes and the orphan read now run with a transaction-local `app.allowed_profiles = '*'`.
- **The posbox `point_of_sale` stub could be indexed as `point_of_sale` in odoo12-18 (F15):** the scan now picks one deterministic winner per name (3-part version, then shallower path) and keeps the stub as a shadowed path; a node written from the wrong path is re-written by the next plain run.
- **Untracked manifests were indexed as modules (F7):** a local `.odoo-ai/` tree produced 313 phantom modules and 123 wrong paths in a local tvtmaaddons13 clone. Only git-tracked manifests are modules now.
- **A long-form manifest version decided the module's Odoo version:** `16.0.1.0.0` on a 17.0 branch was keyed 16.0. The standard branch name decides; a mismatch is flagged (`version_mismatch`, `version_raw`).
- **`cli_help` for v16 and v19 matched stale upstream text:** v16 gains `--log-config`; the v19 `--dev` help drops the removed `werkzeug` bullet (verified against the stable branches).
- **`check_module_exists` EE guard:** applied from each guard row's `since_version` only, and an indexed edition (CE / Viindoo / OCA / custom) now wins over the curated EE guard list.
- **`profile_inspect` / `module_inspect`:** a session pin no longer narrows reads of an explicitly named profile; an admin narrowing by `profile_name` sees the shared base profiles a tenant of that profile sees; trees close per ADR-0023; `module_inspect(method='tests')` reports a failed query as unavailable (not "no tests") and counts every class; `profile_name` descriptions no longer promise parent-profile content.
- **Resource cache never stores a degraded body:** `odoo://` bodies rendered while the ledger was unreachable were cached for the full TTL.
- **Test-surface graph (F2, F11/L4, F40, F41, F46):** a test class inherits only a base its module can import (no false `INHERITS_TEST` to a same-named class of an unrelated module); one run leaves the child -> helper projection edge in place; a class that stops being a helper loses its projection; an addon helper shipped by two repos is visible to both owners' tenants; `COVERS_*` edges a test no longer derives are removed.
- **OWL / core-symbol edges (F47):** an OWL component extends the parent its file imports and drops a parent it no longer names; `BOUND_TO` targets the defining Model node only; `USES_CORE_SYMBOL` binds deprecated symbols only (the `removed` arm could never match).
- **Lifecycle signals:** a skipped repo's `lifecycle_attention` states what stands now, not a past run's signal (F38); `index-repo --all` reports profiles with no repo as `profiles_empty`, not as indexed ok (F39); `lifecycle-audit` predicts self-heal re-writes on incremental and full runs too (F44); lifecycle, post-pass and pattern-sentinel reads no longer raise Neo4j unknown-property / unknown-relationship / unknown-label warnings on graphs that lack the key (F50, incl. `_SeedMeta` on a never-seeded graph); the entity prune deletes embeddings on the run's own connection (F51).
- **A named-zone datetime could crash the indexer process (SIGSEGV):** the neo4j driver packs an aware datetime by calling `tzinfo.utcoffset()` with its own `neo4j.time.DateTime`, which CPython's C `zoneinfo` misreads for a named zone (e.g. `Asia/Ho_Chi_Minh`). Every datetime sent to Neo4j now goes through one helper that converts it to the fixed UTC offset (`writer_neo4j.utc_for_neo4j`). Same driver code in 5.28.6 and 6.3.1, so no dependency change.
- **A repo that excludes a module another repo still ships leaves the module (G2):** flipping a co-owned module to `installable: False` (or license skip / unparseable) left the excluding repo's profile on the node; the reconcile now drops that owner like a co-owner's retirement (survivors re-write it; its embeddings go). A module only one repo shipped still leaves through the orphan sweep.
- **`index-repo --no-embed` removes the embedding rows of pruned entities (G1):** deleting needs no embedder; rows of entities the parse no longer produces go (matched by chunk type + entity, counted first), no new embeddings are computed.
- **`index-repo` / `lifecycle-audit` help texts** state current behaviour: `--full` is a re-parse/backfill, not a cleanup; `--no-retire` and `--allow-mass-retire` cover the entity prunes; `--fail-on-findings` lists every finding kind (G3).
- **A co-owned module is no longer re-owned while an unsynced repo may still ship it (D1):** when one repo dropped a module another synced repo still ships, the reconcile reset the node (and subtree) to the synced survivors at once, so a third repo that also ships it but had not synced yet (typical right after a deploy) lost the module from its profile until its next non-skip run. The owner drop (pending retirement, excluding co-owner, Web UI repo delete) now applies the same potential-owner rule (F48) as a retirement: undecidable (kept, attention, exit 3) for a pending name, `excluded_owner_waiting` for an excluding co-owner, re-evaluated next run.
- **A module re-written by a concurrent run during its retirement keeps its fresh children (D2):** the concurrent re-MERGE guard of `retire_modules` checked only the Module node once; a run of another profile that re-wrote the module mid-cascade lost the fields/views it had just written, while the Module survived and the ledger showed it present. Every child delete now keeps nodes written at or after the retiring run's start (`written_at`, epoch-millisecond compare), and a Module that survives the final step is reported `skipped_recent` (embeddings and ledger untouched, retried next run).
- **A tracked manifest that cannot be read no longer retires a shipped module (E2E-D1, data loss):** `parse_manifest` swallowed `OSError`, so a manifest with a permission or I/O error was classed `unparseable`; the node had no `present` row left and the orphan sweep deleted the module and its subtree (real run: `to_approvals`, 278 nodes) with exit 0 and no attention. A tracked manifest that exists but cannot be read now makes the scan incomplete (G-A `scan_incomplete`: nothing of the repo retires, exit 3, `lifecycle_attention` names the file); the module is neither present nor excluded that run. A manifest that is read but does not parse keeps an indexed module as it is (never swept, never dropped as an excluding co-owner) until it parses again, raising the soft signal `manifest_unparseable` (exit 3 + attention, the repo's other retirements proceed; `lifecycle-audit` finding `unparseable_kept`). Only a genuinely absent manifest retires a module.
- **Retired answers show the HEAD the retirement was recorded at (E2E-D2):** the reconcile never passed the repo HEAD when it recorded a row `retired`, so every retired answer read "recorded at <date> (branch HEAD not stamped yet))" (with a doubled parenthesis). The row now carries the retiring repo's HEAD, and the line reads `(recorded at HEAD <sha7> on <date>)` (or `(recorded on <date>)` for a row whose repo is gone).
- **An empty XML file no longer marks its module's parse degraded (E2E-D3):** lxml rejects a 0-byte (or whitespace-only) document ("Document is empty"), which marked the module degraded (never entity-pruned) and set `lifecycle_attention` on every run with exit 0 (real case: odoo 16.0 `mass_mailing/data/mass_mailing_data.xml`). An empty file now defines nothing and is no failure.
- **Migration 0003 re-run:** a ledger row whose `repo_id` points at a hard-deleted repo no longer aborts the FK re-add (F13).
- **Admin repos page:** loads repos from `/profiles` instead of a `GET /api/repos/repos` route that never existed (F31).
- **Unit test run:** `make test` never selects browser tests, and a browser that cannot launch skips instead of poisoning every later async test.

### Added

- **Module lifecycle ledger `module_presence` (ADR-0056):** one row per (repo, module name) with state (`present` / `excluded` / `retired`), reason, first/last seen, removing commit, successor (git rename or `old_technical_name`), resurrection count, complete-parse record; history survives repo/profile delete (FK `ON DELETE SET NULL`); RLS policy like `embeddings`. `repos` gains `presence_head_sha`, `lifecycle_attention`, `lifecycle_attention_at`.
- **`python -m src.indexer lifecycle-audit (--profile P | --all) [--version V] [--json] [--fail-on-findings]`:** dry run of the next index run (writes nothing, takes no lock, no fetch); JSON schema `osm.lifecycle-audit/3`; exit 4 on findings with `--fail-on-findings` (exit 0 otherwise). Weekly unit `docs/deploy/odoo-semantic-lifecycle-audit.{service,timer}`.
- **`index-repo --no-retire`** (incident escape hatch: scan and write, delete nothing) and **`--allow-mass-retire`** (one-shot bypass of the mass-retire / entity-prune gates, never in a timer); exit code **3** when the lifecycle needs an operator.
- **Lifecycle on the read side:** `check_module_exists` YES shows `Last seen: HEAD <sha> on <date> [repo]` (per repo when several own it) and a version note on a mismatch; `check_module_exists` / `describe_module` NO show the ledger block (state, removing commit subject, `Renamed to`), `Renamed from`, `Present at other versions` listed explicitly, the dependency-stub line, and point to the successor. Tool / resource count unchanged (31 / 9).
- **Intra-module entity and relationship prune** with per-module skips (degraded parse, shared, undecidable owner) and a soft mass-drop gate; **shared-module prune** with a bounded post-deploy bootstrap (`OSM_SHARED_PARSE_BOOTSTRAP_PER_RUN`, default 60 modules per repo per run, read on every run).
- **Web UI repo JSON:** `presence_head_sha`, `lifecycle_attention` (admin only), `lifecycle_attention_at`, `lifecycle_counts` on `/api/repos/profiles` and `clone-status`.
- **`profile_inspect` counts:** "Owned by this profile" and "Including ancestor profiles (...)" side by side; coverage shows `own`, `with_ancestors`, `indexed_elsewhere`.
- Runbook `docs/deploy/runbooks/module-lifecycle-cleanup.md`; env vars `RETIRE_LOCK_WAIT_SECONDS` (900), `WEBUI_LIFECYCLE_LOCK_WAIT_SECONDS` (20), `LIFECYCLE_AUDIT_QUERY_TIMEOUT_SECONDS` (120), `OSM_SHARED_PARSE_BOOTSTRAP_PER_RUN` (60) - `docs/operations/timeouts.md`.

### Changed

- **Retirement is unconditional:** every `index-repo` run retires what no repo ships any more, under gates G-A (scan complete and trusted) and G-B (more than 50% and at least 20 modules, or all of them). A tripped gate deletes nothing, sets `repos.lifecycle_attention` and exits 3.
- **G-B also guards the first run after the deploy (D3, owner decision):** while the ledger has never reflected a repo (`presence_head_sha` NULL: the first runs after the deploy, a new registration) its mass gate compares the scan with the Module nodes the GRAPH attributes to the repo (`repo_id`, or its profile + basename), per `(version, name)`. A scan that no longer covers more than half (and at least 20) of them - untracked or gitignored manifests, a broken checkout, a mass re-key to the branch version - trips `mass_retire`: the repo stays unsynced, the orphan sweep keeps every orphan of its profile, exit 3 + attention, until a confirmed `--allow-mass-retire` run. Normal ghost cleanup of the other repos proceeds. `lifecycle-audit` predicts the same (`gates.baseline = "graph"`).
- **`--gc` is deprecated and has no effect** (still accepted; logs a warning). The Web UI no longer offers a GC option; its API still accepts `gc` and logs it as deprecated (G4). `--full` is no longer needed for cleanup; it remains the way to backfill a new index-time property, and now also entity-prunes every module it re-parses.
- **A run where nothing changed skips the version-wide post-pass (E2E-D4):** the post-pass (same-name INHERITS, OWL edges, test-surface edges and COVERS_*) re-derived every edge of the version on every run, about 22 s for odoo17 + tvtmaaddons17 even when every repo took the unchanged skip. A `PostPassState` node per version is marked dirty before any repo write and by every lifecycle delete, re-own and `index-core`, and is stamped clean with a digest of the deriving code; a clean version is skipped (no-change run 23.2 s -> 0.7 s; a forced post-pass afterwards changed no edge). A deploy that changes the derivation re-runs it once.
- **The unchanged skip** additionally requires `presence_head_sha == HEAD` and no `needs_rewrite` module; otherwise a repo takes the sync path (scan + ledger, no re-parse of unchanged modules). The first run after the deploy is a sync run for every repo.
- **Version rule:** the standard branch name (`X.Y`, `saas-X.Y`) is the module version; a non-standard branch falls back to the profile version; disagreements raise `lifecycle_attention`.
- **Existence on the read side is `size(profile) > 0`:** a profile-less dependency stub answers "No" to every caller, admin included.
- **Web UI delete/rename** waits at most `WEBUI_LIFECYCLE_LOCK_WAIT_SECONDS` for the git and ledger locks, else HTTP 409 with `Retry-After` and nothing changed.
- `describe_module` always ends with a `Next:` footer; `test_class_inspect` prints `Inherits (direct):`.
- Removed `Neo4jWriter.gc_stale_modules` and `delete_modules_scoped` (replaced by `retire_modules` / `drop_module_owner` and the ledger reconcile). `ops/cleanup_noninstallable_stale_modules.py` is deprecated (kept one release).

### Migration

- **`0003_module_presence`**: run `python -m src.db.migrate`, then `ops/regrant_osm_reader_after_migration.sh` (SELECT on `module_presence` for `osm_reader`). New Neo4j indexes are created by `setup_indexes()` at the start of the next index run.
- **No manual cleanup:** the first normal `index-repo --all` (no `--full`, no `--gc`) syncs every repo and removes the ghost modules. Before deploying, run the read-only F24 check (Module nodes with a real path and an empty profile read "No" after the deploy) and follow `docs/deploy/runbooks/module-lifecycle-cleanup.md`.
- **Enable `odoo-semantic-lifecycle-audit.timer` only after the shared-module bootstrap drained** (every audit finding 0; about 11 nightly runs for a CE clone): it runs `--fail-on-findings` and would alert weekly on the backlog.
- **`cli_help` v16/v19 corrections** are curated CLI data written by `index-core`: re-run `python -m src.indexer index-core --source <odoo checkout> --version 16.0` (and `19.0`) to apply them.
- **Development databases only:** `0003_module_presence` was edited on the branch after it was first applied (last edit: `last_full_parse_*`). yoyo applies a migration once by id, so a dev/staging database migrated from an earlier branch commit fails with `UndefinedColumn`; apply `migrations/0003_module_presence.rollback.sql`, delete its `_yoyo_migration` row and migrate again. No released database ran an earlier 0003.
- Never put `--allow-mass-retire` in a timer or drop-in. Rollback: redeploy 0.18.x - its Web UI returns repo rows unredacted, so clear `repos.lifecycle_attention` first (it can name other tenants' repos), and rolling back re-opens the tenant leaks fixed here; a module retired by mistake comes back with `index-repo --full` of its owner's profile.

### Also in this release (merged to master before #373/#378)


- **Backfill now prunes curated patterns removed from `patterns.json`, preserving admin-created rows (R1 sibling, Postgres layer):** `ops/backfill_patterns.py` syncs the curated `patterns.json` SSOT into the Postgres `patterns` table (the reseed source-of-truth read by `seed_patterns.run()`), but was UPSERT-ONLY (`INSERT ... ON CONFLICT DO UPDATE`) with no delete - so a curated `pattern_id` renamed/removed in `patterns.json` (e.g. #362's `owl2-component-v15` -> `owl1-component-v15`) left the OLD row in the DB forever, and because the DB is the reseed source it re-propagated the stale id to Neo4j/pgvector on every reseed (the R1 Neo4j prune could not clean it, since the DB still listed the stale id as live). Same orphan-on-rename class as R1/F2, one layer down. Fix: after the upsert, `_prune_curated_removed` soft-deletes (`soft_deleted = TRUE`, recoverable; the reseed reads `WHERE soft_deleted = FALSE`) curated rows whose `pattern_id` is no longer in `patterns.json`. **Admin-safety (the #1 requirement):** the `patterns` table also holds admin-created rows (net-new ids via the web UI), so the prune is SCOPED to `updated_by IS NULL` - backfill never sets `updated_by` (curated rows are NULL); admin create/update/soft-delete always set it (NOT NULL) - and therefore NEVER soft-deletes an admin-created or admin-edited row. EMPTY-GUARD: an empty json id set prunes nothing (a failed/empty load can never wipe the catalogue), mirroring the R1/F2 guards. Prune is default-on (backfill IS the SSOT sync) with a `--no-prune` escape hatch for a partial/hand-edited json; a safety log names every soft-deleted id. `backfill()` now returns `(inserted, updated, pruned)`. New postgres integration tests in `tests/test_backfill_patterns.py` (curated rename pruned; **admin row preserved**; empty-json prunes nothing; owl2->owl1 transition; idempotent). No schema migration. KNOWN follow-ups: an admin-EDITED curated pattern later removed from json lingers (deliberate - the `updated_by` discriminator cannot tell admin-created from admin-edited; the safe default is to never touch an admin-touched row); and a remove-then-re-add of a curated id does not auto-resurrect the soft-deleted row (fast-follow, same discriminator).
- **`delete-webui-user` CLI now blocks deletion of a user who owns live pattern rows (adversarial review of the above, data-loss closure):** the admin-safety scoping above relies on `updated_by IS NULL` meaning "curated, backfill-owned" forever once an admin sets it NOT NULL - but `patterns.updated_by REFERENCES webui_users(id) ON DELETE SET NULL`, and `python -m src.manager delete-webui-user` (`src/db/auth/_user.py::delete_user`, a real hard DELETE, not the GDPR `purge_user_account` tombstone path) is a production-reachable command. Deleting a user who had created or edited a pattern would silently flip that pattern's `updated_by` back to NULL, so the VERY NEXT `ops/backfill_patterns.py` run would misclassify it as curated and soft-delete it if its `pattern_id` is absent from `patterns.json` - a genuine admin-data-loss path the prune's own safety invariant did not anticipate. Fix: `_cmd_delete_webui_user` now queries `patterns WHERE updated_by = <user> AND soft_deleted = FALSE` before deleting and refuses (exit 1, listing the affected `pattern_id`s, no bypass flag) until those rows are re-attributed (any admin `PATCH /api/admin/patterns/{id}` re-sets `updated_by`) or explicitly soft-deleted. New tests in `tests/test_manager_cli_delete.py` (RED on the unguarded CLI: the owning user's delete succeeded and orphaned the pattern's `updated_by`; GREEN once the guard blocks it; a control test confirms deletion still succeeds once the pattern is soft-deleted first). No schema migration.
- **Orphaned `PatternExample` node on `pattern_id` rename now pruned (R1, issue #362 follow-up):** a `PatternExample` is MERGE-keyed on `pattern_id` ALONE, and the Neo4j writer `write_pattern_examples` was MERGE-only with NO prune step, so renaming a pattern_id in `src/data/patterns.json` left the OLD id's node in the graph forever - reachable via the `odoo://{version}/pattern/{pattern_id}` resource (direct-id fetch), serving stale content. This is exactly the gap the #364 `owl2-component-v15` -> `owl1-component-v15` rename exposed: pgvector is already a clean DELETE-then-INSERT (`seed_patterns._write_pgvector_with_embedder`) so `suggest_pattern` semantic search was clean, but the Neo4j direct-id path was not. The writer now takes a `prune` flag and, after MERGE-ing the incoming catalogue, DETACH DELETEs every `PatternExample` whose `pattern_id` is NOT in the incoming list - mirroring `prune_framework_test_helpers` (the #362 TestHelper prune of the same shape) for style, logging and idempotence, and put INSIDE the writer (the SSOT) so both reseed paths inherit it. **Defensive contract:** because the prune is necessarily GLOBAL (PatternExample carries no version/profile/repo in its identity), `prune=True` is passed ONLY on the FULL-catalogue write path - `seed_patterns.run()` prunes only when `odoo_version_min_filter is None` and the `seed-patterns` CLI only when `--version` is unset - because a version-filtered run (`_load_patterns` keeps only entries whose `odoo_version_min` matches) is a PARTIAL batch, and a global prune there would wipe every other version's live patterns. An empty incoming list never prunes (early return), so a transient empty load can never wipe the catalogue. **Ops:** cleaned on the next full pattern reseed (the nightly `index-repo` auto-reseed via the `_SeedMeta` sentinel, or `python -m src.indexer.seed_patterns` with no `--version`); no schema migration (the `pattern_id` MERGE key is untouched). Tool/resource surface unchanged (31 tools / 9 resources). New integration test `tests/test_writer_patterns_prune.py`; `IndexWriterProtocol.write_pattern_examples` signature + docstring updated. ADR-0054 (prune pattern precedent); ADR-0003 (PatternExample storage).
- **Admin pattern CRUD now INVALIDATES the reseed sentinel instead of stamping it (F1, PR #368):** an admin create/update/soft-delete of a pattern via the web UI commits only to the Postgres `patterns` table; the same request then called `_bump_sentinel()` -> `recompute_sentinel_sha()`, which stamped the `patterns_neo4j`/`patterns_pgvector` `_SeedMeta` sentinels to the CURRENT post-write DB-content SHA - before any Neo4j/pgvector write. Because `seed_patterns.run()`'s reseed gate recomputes the identical SHA from the identical DB rows, it then saw `current == stored` and SKIPPED, so the admin's edit NEVER reached Neo4j `PatternExample` nodes or pgvector `embeddings` (the endpoint's own `"reseed_status": "pending"` response was aspirational, not honored). Introduced in `621616b` (the DB-primary SHA unification that fixed a prior *perpetual*-reseed bug over-corrected into this *never*-reseed bug); violated ADR-0007 D6 ("sentinel stamped only AFTER a successful seed"). Fix: the CRUD path and the manual `POST /sentinel/recompute` endpoint now call a new `invalidate_patterns_sentinel()` that CLEARS all three sentinel keys (`patterns_neo4j`, `patterns_pgvector`, and the legacy `patterns` fallback), so the next `index_profile()` reseed sees drift and propagates; `run()`'s stamp-after-successful-seed is untouched (no perpetual reseed). Best-effort when Neo4j is down (the DB write already committed; a later reseed self-heals) so a CRUD request never fails on Neo4j reachability. `recompute_sentinel_sha()` is retained for the stamp-after-a-real-seed/diagnostic case with a loud do-not-call-from-CRUD warning. New un-mocked integration test `tests/test_admin_patterns_propagation.py` asserts the edit reaches Neo4j after the next reseed; the pre-existing `test_crud_then_run_then_skip_cycle` (which had MASKED the bug by hand-forging a stale sentinel) was rewritten to assert the real behavior. ADR-0007 D6-CRUD (new note).
- **Version-scoped prune for LintRule/CLICommand/CLIFlag on `index-core` (F2, PR #368):** the same MERGE-only orphan-on-rename gap fixed for `PatternExample` (R1) existed in the three version-keyed spec writers - `write_lint_rules`/`write_cli_commands`/`write_cli_flags` never deleted a removed id. ACTIVE instance: #364 dropped lint rule `W8140` from v14-v19 (SQL-injection duplicate consolidated onto upstream `E8501`), so a re-index would leave stale `W8140` `LintRule` nodes in six versions forever. Fix: three version-scoped prune methods (shared `_prune_versioned_spec_nodes`) wired into `index_core` after each `write_*`, deleting nodes at that `odoo_version` whose id is not in the run's full live set. Version-scoped by construction (a prune for one version can never touch another). Two mandatory guards: an EMPTY-GUARD (empty live set never deletes - a degraded parse can't wipe a version) and a SOFT-DROP GATE (skip + WARNING if the delete would exceed 50% of the version's existing nodes, mirroring `gc_stale_modules` and ADR-0005's ">20% drop = suspect path refactor"). `index_core` is the sole caller and always writes the full per-version set, so no `prune=` flag is needed (unconditional call, mirroring `prune_framework_test_helpers`). **CoreSymbol (incl. tools_symbols) is deliberately EXEMPT** - its cross-version lifecycle (`added_in`/`removed_in`/`deprecated_in` + `REPLACED_BY`) is consumed by `api_version_diff`/`find_deprecated_usage`/`lookup_core_api`, and a regression test (`test_no_prune_core_symbols_method_exists`) guards that no `prune_core_symbols` is ever added. New version-scoped + wiring tests. ADR-0055 amended.
- **One-time cleanup of stale WRONG `CoreSymbol` nodes from #364 tools_symbols corrections (`ops/cleanup_stale_tools_symbols_364.cypher`, PR #368):** because CoreSymbol is prune-exempt (above), #364's same-version curated-data *corrections* (not lifecycle removals) leave stale wrong nodes a prior `index-core` already wrote: `odoo.tools.pycompat` @ v8.0/v9.0/v10.0 (the module does not exist before v11) and the flat `odoo.tools.image_process` @ v19.0 (re-export dropped from `odoo/tools/__init__.py` at v19; the real path is `odoo.tools.image.image_process`). A one-time, version-precise, idempotent Cypher (4 targeted `DETACH DELETE`s, verified against the `spec_data` diff) removes exactly those; it is explicitly NOT a standing prune (that would destroy CoreSymbol history). Run once during the deploy re-index phase after `index-core` re-runs for the affected versions.
- **Curated version-keyed data audited and corrected across cli_flags, lint_rules, tools_symbols, and `_DEPRECATED_API_SYMBOLS` (issue #364, ADR-0055):** #364 was filed as a PRECAUTION - "hand-curated, version-keyed data with no mechanical oracle" - explicitly NOT claiming a defect existed. An audit across all twelve real checkouts (v8.0-v19.0) proved the risk real: every family had source-verified errors. **The headline finding:** the same real Odoo rename, `track_visibility` -> `tracking`, was wrong in TWO independently-maintained curated artifacts, each carrying a DIFFERENT wrong value - `_DEPRECATED_API_SYMBOLS` (`src/indexer/parser_python.py`) claimed v17, `lint_rules` rule W8167 claimed v16; real Odoo source (grep across checkouts, 0 hits of `tracking=` before v13 vs 51 at v13) puts the transition at v12 -> v13. Two curated facts disagreeing with each other AND with source, on the exact same rename - the duplicate-SSOT failure ADR-0054 exists to end, caught in the wild. **Two independent gaps were stacked on top of each other:** (1) the repo's live-parser drift guards had NEVER RUN anywhere, including on a box with all twelve checkouts on disk - they discovered source via `ODOO17_SRC` etc. defaulting to `/nonexistent/odoo17`, a rival convention to the newer `OSM_ODOO_CHECKOUTS` (`tests/_odoo_checkouts.py` now unifies discovery; legacy per-version env vars are still honoured so no existing setup breaks); (2) waking them was NOT enough - those tests only asserted a flag EXISTS, never that its VALUE was right, so they went from SKIP to PASS while the underlying data stayed wrong, until new content-parity tests were added that compare field VALUES against a live parse, not just presence.

  **Corrections by family:** `cli_flags` - 967 field corrections (441 `default`, 234 `help`, 229 `type`, 63 `status`) across all 12 versions, REGENERATED from the production oracle (deliberately narrow - may only correct an oracle-covered field on an entry the oracle actually saw; never deletes an entry, adds a field, or nulls a curated-only one). Includes `--load`'s default truncated at the first comma, ~15-19 fabricated `type` values per version, help text bled onto neighbouring flags (present even in the freshly-redone v19 file), and `--debug` wrongly marked deprecated toward `--dev` at v8/v9 - a flag that does not exist at v8, a v10+ fact bled BACKWARD. `lint_rules` - W8202 `name_get` carried THREE mutually inconsistent removal claims across v16/v17/v19 (v16 recommended the replacement a version early; v17 said "removed in v17", false - still defined there, deprecated only; v19 said "removed in v17+", contradicting v18's own correct entry); ground truth is deprecated v17, removed v18. W8167 `track_visibility` -> `tracking` corrected v16 -> v13 (see headline). `tools_symbols` - `pycompat` no longer claimed present at v8/v9/v10 (the module does not exist until v11; OMITTED per the schema's own "removed = absent" convention, not flagged "removed"); `image_process`'s signature, frozen and copy-pasted identically across all 7 versions it appears in, corrected per version (`base64_source` v13-v15, `source` v16+, `expand`/`padding` added v18), its fabricated `-> bytes` return annotation dropped (the real function returns base64 text), and the v19 flat `odoo.tools.image_process` is now OMITTED rather than "deprecated" (it raises `ImportError` at v19 - a different thing from "available but discouraged"; `html_escape` stays correctly "deprecated" at v19 as the contrast case, since it genuinely still resolves). `_DEPRECATED_API_SYMBOLS` (`parser_python.py`) - all 25 entries audited; 8 were wrong (`track_visibility` v17->v13, `oldname` v15->v14, `default_get` v17->v19, `html_escape` v17->v15, `_search` conflated a v18 fact with a v19 one), THREE were FABRICATED outright (`float_compare`, `float_round`, `get_modules` claimed deprecations that never happened - their imports are unchanged v8-v19), and `fields_get` is now recorded UNVERIFIED rather than guessed (no semantics change is findable v14-v19 or in git history). The claims now live in a `DeprecatedApiSymbol` dataclass with a CI-pinned parity test, not in a trailing comment - a version fact inside a comment cannot be tested, which is why it rotted. File-level `_note` prose across all 38 curated files was swept too, since the array-only corrections above left the SAME file asserting a corrected fact in one place and stale folklore in another: `@api.multi` removed at v13 not v14; OWL first appears at v14, not v13; OWL 2 (2.8.2) lands at v16, not v15 (v15 is still OWL 1.4.11); OWL is NOT at v3 anywhere through v19 (still 2.8.2); `spreadsheet` present from v12 not v13; `active_test` from v9/v10 not v13; the `openerp` -> `odoo` namespace rename completes at v10, not v9 (v9's `odoo/` dir holds zero git-tracked files). `group_operator` -> `aggregator` at v18 was re-checked on suspicion and found CORRECT (no change needed).

  **Three silent-swallow bugs of the same shape**, each an oracle that quietly stopped being an oracle with zero signal: `parser_cli.py`'s AST walk died on `os.chmod(self.rcfile, 0600)` (a Python-2 octal) at v8, v9 AND v10 - Odoo itself only fixed this to `0o600` at the v10->v11 boundary, ONE VERSION LATER than the codebase's own `openerp`/`odoo` namespace split, so the CLI oracle silently returned zero flags for three whole versions; recovered via the same AST-first/text-regex-on-`SyntaxError` fallback shape ADR-0054 established (v8/v9/v10 now recover 72/66/67 flags respectively; v11-v19 stay byte-identical). Real Odoo v19's `test_lint` `.eslintrc` has a trailing comma (valid JSON5, invalid strict JSON) - `json.loads` raised, the exception was swallowed, and ALL v19 eslint rules were silently dropped in production with zero signal; a narrow lenient loader recovers 13 rules, with a regression test that fails if the real file ever stops needing it. And a live PRODUCTION bug, not just curation drift: `parser_odoo_core.py` emits `odoo.tools.sql.SQL` while curated `tools_symbols` data used the flat `odoo.tools.SQL`, so the string-equality dedup in `pipeline.py` never fired for it and `lookup_core_api("SQL", ...)` deterministically returned the THINNER curated node instead of the fuller parsed one - fixed as a CLASS (any parsed `odoo.tools.<submodule>.<name>` is now also indexed under its flattened alias for dedup), not as a one-off patch for `SQL` alone.

  **Governance - the minimum bar (new ADR-0055):** every curated artifact added to this repo from now on needs ONE of an oracle, a recorded reason it cannot have one, or provenance metadata. Concrete instances landed in this pass: 19 of 69 distinct curated `pylint-odoo` rule_ids collide with a real, currently-assigned OCA code carrying a DIFFERENT meaning (curated `W8110` = "`_columns` deprecated" vs real `W8110` = "missing return after `super()`") - every `lint_rules_*.json` record (603 total across 12 versions) now carries required `rule_id_source` (`"upstream"`/`"osm-local"`) plus `rule_id_collision`; ids were NOT renumbered (`rule_id` is a Neo4j MERGE-key component, externally visible via `lint_check`). `W8140` (OSM-local) and `E8501` (real, Odoo-vendored `_odoo_checker_sql_injection.py`) carried an identical SQL-injection regex at v17-v19, so `lint_check` double-reported one defect - and a test was previously GUARDING that duplication as expected behavior; consolidated onto the upstream `E8501` id from v14 (the same boundary the live gate uses), `W8140` kept only v8-v13 where no live `E8501` oracle is wired. `tools_symbol.schema.json`'s `note` field claimed "shown in tool output" for 204 curated entries that nothing in the load/write/MCP chain read - write (`writer_neo4j_spec.py`) and render (`lookup_core_api`) are now wired; the one remaining loader hop is deliberately left unwired (a reserved file held by concurrent work) and PINNED by a test that will fail the moment the gap should close, rather than left silently latent. `cli_flag.schema.json` was loaded but never actually validated (`_load_schema()` was dead code) - all three families' schemas are now validated by the real `jsonschema` library, each proven capable of FAILING on a deliberately broken record, which caught 11 pre-existing violations (integer `default` where the schema declares string) spanning `cli_flags_12.0.json` through `cli_flags_18.0.json`.

  **Also widened and newly built:** the `lint_rules` live-extraction gate (`LINT_RULES_MIN_MAJOR`) moved 17 -> 14, but deliberately NOT to 13 - v13 has TWO real checker files, one matching the extraction glob (`E8501`) and one not (`E3110`); a partial extraction that silently under-reports was judged worse than an honest exclusion, so v11-v13 stay out with the reason recorded in the constant's own comment (alongside v8-v10, which have no checker source at all). Live coverage moves 3/12 -> 6/12 versions. A `tools_symbols` oracle (`parser_tools_symbols.py`) was built from scratch, mirroring the ADR-0054 AST-first/text-fallback shape: `curated-only` is ZERO at all twelve versions (every curated symbol is found in real source); `oracle-only` is large (600-1500 names per version) and is NOT a defect (the curated set is a deliberately small hand-picked subset; `odoo.tools` genuinely re-exports hundreds of names, including stdlib names leaking through `import *` on files without `__all__`). Two recovery modes were needed: `html_escape` (a module-scope `if`/`else` def at v8-v13, becoming a plain assignment from v15+ - recovered by descending into `If` bodies and tracking every non-underscore top-level `Assign` target) and `ustr` (never a def/class/assign at all - bound in `misc.py` via `from odoo.loglevels import ustr` and re-exported by `from .misc import *` - recovered because `ImportFrom` targets now contribute to a module's public surface).

  **Operators:** run `index-core --source <checkout> --version <X.0>` per version to pick up every correction above in an already-deployed graph - these are all `spec_data/*.json` curated facts written by the `index-core` pass, not the ordinary per-profile reindex. No special urgency: nothing here is a security fix, and every finding was a wrong or missing FACT, not a crash. **Going forward:** the two dormant guard classes now run on every CI pass and on any dev box with `OSM_ODOO_CHECKOUTS` set (default `~/git`), and the new content-parity tests catch a future VALUE drift, not just a missing entry. No version bump; tool/resource surface unchanged (31 tools / 9 resources); no schema migration (the new `rule_id_source`/`rule_id_collision` properties are additive on the existing `LintRule` MERGE key). ADR-0055 (new); ADR-0054 amended.

- **`test_base_classes` is now genuinely per-version (issue #362, ADR-0054):** the framework test-base-class menu (TransactionCase, SavepointCase, HttpCase, Form, ...) returned the IDENTICAL 11-entry list at every indexed Odoo version, v8 through v19, because `seed_framework_helpers(odoo_version)` used its version argument only to stamp the written node and then wrote all 11 entries of a flat, version-blind `_FRAMEWORK_BASES` dict unchanged under every version - correct Cypher and version resolution over uniformly wrong data. Concrete wrong strings this fixes: `SavepointCase` shown as `"(deprecated alias, v8-v15)"` at every version incl. v19 (real: present v8-v16, deprecated from v15 via a genuine `__init_subclass__`/`warnings.warn`, REMOVED at v17 - it was never an alias); `TreeCase` shown as `"(v14+)"` (real window v11-v14 - inverted, pointing agents at a class absent from v15-v19); `BaseCase` shown as `"v10+"` (real: v8+); `HttpCaseCommon` seeded at all 12 versions (real: v14 ONLY); `Form`/`O2MForm` shown as `"v14+"` (real: v12+, relocating to `odoo/tests/form.py` at v17). A second, independent copy (`_static_framework_bases` in `src/mcp/tools/test_tools.py`, the empty-graph fallback) carried only 4-5 classes and disagreed with the graph's 11 at nearly every version - both copies are now deleted. New single source of truth `src/indexer/framework_bases.py`: one feature-owned `VersionRegistry` with 7 eras per ADR-0052, plus an independent AST-oracle/text-regex-fallback parity test (`tests/test_framework_bases_parity.py`) that fails CI the moment the curated table drifts from a real parse - this is what makes it parse-VERIFIED curation, not "a curated table again". `framework_bases(v)` is now the READ-SIDE AUTHORITY for both the writer and `test_base_classes` (the graph is consulted only to enrich `file_path`/`line` by name-join, never to decide which classes appear) - **the menu and the `name=` drill-down are correct at DEPLOY, on every already-indexed server, before any reindex runs.** The drill-down also no longer falls back to printing the whole menu on a miss - it now states the real window, deprecation point, removal point, and replacement for the queried name. **A reindex IS still needed to clean up the graph itself:** before this fix nothing in `src/` could ever delete a `TestHelper` node (the writer was MERGE-only; `gc_stale_test_nodes` covers `TestClass`/`TestMethod` only; `delete_module_subtree`'s cascade excludes `TestHelper`), so a class removed from an era (e.g. `SavepointCase` at v17+) would sit in the graph forever. The writer gains `prune_framework_test_helpers`, wired into the version-wide `reconcile_test_surface` post-pass that runs on every profile-index pass - operator command: `index-repo --profile <name>` or `index-repo --all` (the existing nightly cron already does this; `--full` is not required for the prune specifically, though it remains the standard periodic hygiene pass for other stale-node classes). Verify: `MATCH (h:TestHelper {module:'@framework', odoo_version:'17.0'}) RETURN h.name ORDER BY h.name` should return exactly 7 names with no `SavepointCase`. Tool/resource surface unchanged at 31 tools / 9 resources; no schema migration (`TestHelper` MERGE key `(name, module, odoo_version)` untouched; only the non-key `file_path`/`line` properties move from always-null to sometimes-populated, coalesce-ON-MATCH so a source-less reseed never wipes prior enrichment). Also fixes the identical folklore in `src/data/patterns.json`'s `test-savepointcase-v8-v15` pattern (743b7d4) and two pre-existing ADR-0023 tree-grammar defects in the rewritten formatter. ADR-0054; ADR-0051 amended.
- **Version-scope cross-repo dependency propagation (ADR-0007 W14 over-reset fix):** the incremental reindex's cross-repo dep propagation re-indexed and re-embedded FAR more repos than needed. `src.indexer.cross_repo.find_dependent_repos` already scopes its Neo4j `DEPENDS_ON` query to one `odoo_version` and returns bare repo BASENAMES, but `RepoStore.get_repo_ids_by_local_path_basenames` (`src/db/repo_registry.py`) matched those basenames against `repos.local_path` with NO version filter - so a single upstream change at one version reset the SAME repo cloned in every version's profile (e.g. `tvtmaaddons` spans 12 profiles v8-v19 -> reset 12x). On the first post-fetch catch-up run this ballooned the embedding backlog into a 10h+ slog. Fix: thread the already-in-scope `odoo_version` into `get_repo_ids_by_local_path_basenames` and add `JOIN profiles p ON r.profile_id = p.id AND p.odoo_version = %s`. This only NARROWS the cross-VERSION over-reset (verified: zero genuine same-version basename collisions exist today); it preserves real cross-profile SAME-version propagation (e.g. `viindoo_internal_17`'s `saas-infrastructure` DEPENDS_ON `standard_viindoo_17`'s `tvtmaaddons`), so no legitimate reset is dropped. The "safe, over-eager" same-version-collision fallback + WARNING and the `--full`/`_is_incremental` gate are untouched. Schema-free, no migration, no re-index required (purely forward-looking on future incremental runs). ADR-0007 W14; MED-3 tenant-blindness stays separately deferred. (ADR-0007 + INDEX.md amended to reflect the fix.)
- **Nightly reindex now fetches upstream before scanning (fetch-gap fix):** the scheduled reindex (`index-repo --all`, systemd timer 03:30) previously only read each clone's LOCAL git state (`rev-parse HEAD` / `merge-base` / `diff` in `incremental.py`) and never ran `git fetch`, so when an upstream branch advanced (a merged PR) local HEAD still equalled `repos.head_sha` and the repo was silently skipped - upstream merges were structurally invisible to the cron (only the on-demand web `clone-all` path ever refreshed a clone; ADR-0035 documented "a cloned repo is never refreshed in-place"). `_index_repo` now calls a new `refresh_before_scan()` FIRST, reusing `src.git_utils.refresh_repo` (`git fetch --prune` + `reset --hard origin/<branch>`, ADR-0035 SSH hardening: pinned known_hosts, StrictHostKeyChecking=yes, 0o600 tempfile key) under the SAME per-repo advisory lock the cloner uses (`_repo_git_lock`, ADR-0035 D2), so a scheduled fetch and a concurrent `clone-all` for one repo serialize instead of racing on `.git/index.lock`. On by default; opt out per run with `--no-fetch`. **Admin-triggered reindex in the web UI (per-profile reindex, reset-and-reindex, and index-all routes in `src/web_ui/routes/repos_indexing.py`) now ALSO refreshes each clone (`git fetch` + `reset --hard origin/<branch>`) by default, the same as the nightly cron** - this is intended so a manual reindex picks up merged upstream PRs too; the CLI `--no-fetch` flag opts out for on-disk-only runs (the web routes keep fetch on). FAIL-SAFE: any fetch/SSH/network error is logged and swallowed (index the on-disk state) so network reachability never becomes a hard dependency of the nightly job; benign lock contention logs at INFO, genuine fetch failures at WARNING. SSH keys are resolved through ONE shared leaf SSOT `src.ssh_key_resolve.resolve_ssh_key_pem` (used by BOTH `refresh_before_scan` and the on-demand cloner, so they cannot diverge): it decides by URL scheme (`is_ssh_url`), decrypts via a new `src.crypto.decrypt_private_key` (the web `ssh_keys.py` wrapper now delegates to it), and raises `SshKeyUnavailable` for an SSH-scheme repo with no usable key - which is SURFACED (WARNING + skip fetch, index on-disk) rather than run as a doomed keyless SSH fetch that would silently leave the clone stale. `src/indexer` never imports `src.web_ui` (the resolver's deps are `src.git_utils` + `src.db` + `src.crypto`, none of them web) - enforced by a new import-discipline test. No schema/migration, no tool/resource surface change (still 31 tools / 9 resources).
- **Reindex unit now provisioned with FERNET_KEY (completes the fetch-gap fix above):** `odoo-semantic-reindex.service` gains `LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY`, the same systemd credential-store delivery already used by `odoo-semantic-webui.service` and `odoo-semantic-backup.service` (ADR-0020). Without it, the fetch-before-scan step added above was inert in production: every indexed repo is SSH, and fetching an SSH repo requires decrypting its stored key via `src.crypto`, which requires FERNET_KEY - the unattended nightly timer runs as `odoo-semantic` (not root), so it cannot use the root-only `osm-fernet-run` wrapper the way ad-hoc CLI runs do. Config-only change; apply with `systemctl daemon-reload` (oneshot unit, no restart needed). **Sibling gap closed the same way:** `docs/deploy.md` §3.6's monthly `--full --gc` cleanup command (also reaches `refresh_before_scan` via `index-repo --all --full --gc`, same as the nightly timer) previously used a bare `systemd-run` invocation with no `LoadCredential=`, silently hitting the identical fetch-fails-fall-back-to-on-disk gap on every manual monthly run; the doc now uses the existing `osm-fernet-run` wrapper (`docs/deploy/osm-fernet-run`, already used for ad-hoc backup/restore/rotate-fernet CLI runs), which already wraps `-p LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY`. Docs-only, no code change for this part. Audited every other OSM systemd unit/timer (`index-core`, `reembed-stubs`, `audit-repo`, `seed-patterns`, backup, TTL cleanup, alert) - none of them call `refresh_before_scan`, so no further FERNET gaps found; the webui-spawned reindex subprocess already inherits `$CREDENTIALS_DIRECTORY` from its own `LoadCredential`-provisioned parent unit. **Doc sweep for the same gap:** synced every other stale FERNET-consumer reference found across `docs/` to the 3-consumer fact (webui, backup, reindex) - `docs/deploy.md` (§12 resolution order, Option B enumeration, credstore-rollout restart list, and the indexer-needs-FERNET/MCP-does-not line), `docs/adr/0020-fernet-key-delivery.md` (provisioning-order line + hard-fail note), `docs/deploy/install-runbook.md`, `docs/deploy/reindex-v8-v19-runbook.md`, `docs/deploy/disaster-recovery.md`, and `docs/deploy/runbooks/fernet-provision.md` (previously scoped to webui+backup only, now covers all 3 including the oneshot-unit nuance that reindex needs `daemon-reload`, not a `restart`, since it has no persistent process).

## [0.18.0] - 2026-06-29 - Module identity card + edition reclassification + extended manifest metadata (issue #121); zero-warning reindex + asset/report indexing (ADR-0052); graph reconciliation (#117); dependency-closure VLP removal (ADR-0048)

- **Index a module identity card (#121 P2):** the human-authored display name (`shortdesc` = `manifest['name']`, e.g. "E-Invoice - VNIs VN-Invoice Integrator") and raw `author` (`manifest['author']`) are now indexed on the Module node ALONGSIDE the normalized `copyright_owner` (ADR-0036, unchanged). `check_module_exists` renders an "Identity (from indexed manifest):" block and `describe_module` shows the display name as the top header line plus the author in the Manifest sub-tree (both rendered only when non-NULL - graceful degrade before backfill). The server exposes RAW data + a provenance label and does NOT classify brand/provider; the display name surfaces the provider directly, fixing the issue #121 factual errors (VNIs read as "VNPT"; MISA meInvoice omitted) at the source. New shared `_normalize_author()` helper (str|list -> str|None), DRY with `_derive_copyright_owner`. ADR-0053.
- **Edition reclassification + verbose 3-tier labels (#121 P5):** `_detect_module_edition` now classifies an OPL-1 module authored by Viindoo/TVTMA (e.g. `l10n_vn_viin_accounting_meinvoice`, which lacks the `viin_`/`to_` prefix) as `viindoo` instead of `custom` - placed after the OEEL-1 check so the ADR-0036 invariant "OPL-1 != enterprise" is preserved (0 false-negatives on 743 real Viindoo modules). Edition labels are sharpened to carry free/paid/not-resold semantics ("Community (CE) - free, bundled with Odoo CE" / "Viindoo Commercial - paid Viindoo subscription app" / "Odoo Enterprise (EE) - Odoo S.A. licensed, not resold by Viindoo"); the #263 guard (a `viindoo` module never reads "Odoo Enterprise") is preserved. INTENDED: the custom(4)->viindoo(2) shift moves the ORM same-name edition tiebreak (ADR-0013 tier 4) so a reclassified Viindoo module ranks as Viindoo - locked by an ordering integration test.
- **New `profile_inspect(method='coverage')` (#121 P1/Rec.4):** module coverage by category for a profile, with a data-driven superset-diff (`in_profile` vs `indexed_elsewhere` = in-scope total minus in-profile) flagging categories that may be under-represented, plus a caveat routing to live-verify ("Absence from this list != absence from the product ... cross-check live `ir.module.module`"). No new tool (method on the existing discriminator, ADR-0028) - tool/resource surface unchanged (still 31 tools / 9 resources). Tenant choke ADR-0034 + read bounds ADR-0050. (Coverage tree indent corrected to ADR-0023 grammar + stale docstrings cleaned in review #348.)
- **Extended manifest metadata indexed (#121 follow-up):** nine more raw manifest keys on the Module node, same pattern as shortdesc/author (default `None`, coalesce-ON-MATCH, MERGE key untouched): `description` (full), `website`, `live_test_url`, `demo_video_url`, `support`, `sequence`, `old_technical_name`, `price`, `currency`. `installable` is intentionally NOT indexed (gate-only - every indexed node is installable). `check_module_exists` and `describe_module` now also surface `website`, `price` ("`<price> <currency>`", rendered even at 0.0), and `old_technical_name` when non-NULL; `live_test_url`/`demo_video_url`/`support`/`sequence` are index-only. `describe_module` gains an opt-in `include_description: bool = False` param: when True it appends the full manifest description as a "Description" block (default keeps the overview lean; backward compatible, tool count stays 31).
- **Ops note - re-index required:** `shortdesc`, `author`, and the recomputed `edition` are index-time properties written with coalesce-ON-MATCH (a later re-index missing the key never erases prior data). Run a `--full` re-index to backfill them (at minimum the `standard_viindoo_17` profile that contains tvtmaaddons17). The label-text change and the coverage method are read-time and live immediately after deploy - no re-index needed for those. No schema migration; the Module `(name, odoo_version)` MERGE key is untouched.
- **Zero-warning reindex + asset/report/view-condition indexing (#345, ADR-0052):** every re-index used to emit ~400 WARNING/ERROR lines; root-caused to a `.single()` same-name edge-dup bug + log-level policy + parser gaps (0 crashes). Introduces the per-feature `VersionRegistry` convention (ADR-0052: each feature group owns its own version timeline + a single dispatcher, vs one global "era"). Adds `parser_assets.py` (new `AssetBundle` node + `EXTENDS_ASSET_BUNDLE`: era-A `<template>` v8-14 / era-B manifest `assets` dict v15-19), indexes `ir.actions.report` (new `Report` node + `REPORTS_ON`/`USES_TEMPLATE`), and `attrs`/`states` + v17 direct-expression `invisible=`. The four targeted noise classes drop to 0 with no genuine model loss. New Neo4j `AssetBundle`/`Report` nodes + constraints are created by `setup_indexes()` on the first indexer run (zero migration).
- **Version-aware report-type gate (#346/#347):** the report indexing above emitted a net-new "unresolved REPORTS_ON / USES_TEMPLATE" warning class (proven 18/18 real legacy-source gaps, not binding bugs); WARN + template-binding are now gated to genuine qweb reports (v11+), while legacy RML/XSL/controller reports route to DEBUG (the node is still created). Also fixes a pre-existing bug that silently dropped legacy v8-v10 record-form `ir.actions.report.xml` reports, and routes REPORTS_ON-miss WARN/DEBUG by own-module namespace (not dotted prefix).
- **Reconcile OSM graph with on-disk Odoo source (#117):** six grounding fixes - index the curated underscore-rename method family + deprecation-marked aliases; add `res.users.has_group`/`has_groups`; deterministic core-symbol ranking + `api_version_diff` anchor for homonyms (e.g. `flush`); v18 lint rules W8193/W8205/W8213; and ACL/cache deprecated-API edges for `find_deprecated_usage`.
- **`_edition_label` all-NULL fallback (#350):** a module with neither an indexed `edition` nor `license` now reads the verbose "Community (CE) - free, bundled with Odoo CE" label, consistent with every other render path (was a bare, inconsistent "Community (CE)").
- **Dependency-closure VLP removed (#351, ADR-0048):** `module_inspect(method='dependencies')` no longer uses a variable-length `DEPENDS_ON*1..20` path (the #273-class path-enumeration risk); replaced with a per-hop name-deduped BFS bounded by a single wall-clock deadline. Output is identical to before; tenant scope stays in the Cypher choke-point (ADR-0034).
- **Build:** bump `actions/checkout` 6 -> 7 (CI workflow only).

## [0.17.3] - 2026-06-21 - Annassign field extraction + not-found freshness messaging

- Fix: indexer now extracts fields declared via the typed-annotation form `name: Type = fields.X(...)` (ast.AnnAssign), previously only the classic `name = fields.X(...)` form was indexed - fixes false "field not found" for v18/v19 fields such as `res.partner.commercial_partner_id` and `company_id` (#341).
- Add: field/method not-found messages now differentiate "model is indexed but the field/method is absent" from "model is not indexed at this version", so consumers can decide whether to verify against on-disk source (#341).
- Note: no tool/resource surface change (still 31 tools / 9 resources). Requires a `--full` reindex of the v18 and v19 profiles to populate the previously-missed fields.

## [0.17.2] - 2026-06-21 - CLI flag backfill v8-v18 + model_inspect name_filter + startup/reseed cleanup

- **Backfill per-command + db-subcommand CLI flags for v8-v18 (#338):** previously every per-command flag in `cli_flags_8.0.json`..`cli_flags_18.0.json` carried `command_name=null`, so `cli_help('deploy', '13.0')` returned the command with no flags. Indexed the per-command argparse flags for `deploy`/`start`/`scaffold` (v8-v18), `cloc` (v12-v18), and `genproxytoken` (v15-v18) under their correct `command_name`, normalizing positionals to `--<name>` form. Added the `db` subcommands (`load`/`dump`/`duplicate`/`rename`/`drop`) for v16-v18 using the v19 compound-name convention (`db load --move` is v17-only); shared `db` flags are double-indexed under both `command_name=null` and `command_name="db"` per the v19 precedent. Added `--geoip-city-db` as the primary for v17-v18 and marked `--geoip-db` deprecated with `replacement_flag_name="--geoip-city-db"` in v17-v18 only (v8-v16 keep `--geoip-db` as the live primary - see the geoip Fixed bullet below), plus the two gevent memory-limit flags (`--limit-memory-soft-gevent`, `--limit-memory-hard-gevent`) for v18. Source-verified per version against the Odoo source. ~170 new flag entries; behavior-pinning tests in `test_spec_data_cli_flags_curated.py` assert per-command coverage, db-subcommand presence, and the geoip/gevent flags (red-green). No tool/resource surface change (still 31 tools / 9 resources). Closes #338.
- **Add `name_filter` narrowing param to `model_inspect` (#339):** new optional `name_filter: str | None` substring (case-insensitive) filter applied IN-QUERY across the `fields` and `methods` listings of `model_inspect`; `views`/`summary` silently ignore it. The filter is threaded through both the list and the count Cypher queries (`_list_fields_with_inherited`/`_count_fields_with_inherited`, `_list_methods_with_inherited`/`_count_methods_with_inherited`) so the "Showing X of N" footer reflects the post-filter total, and through the Python-side magic-field prelude so synthetic fields filter consistently. `kind` + `name_filter` combine as AND; a 0-match renders the existing `(none)` sentinel (ADR-0023 compliant, no exception). The tool docstring still points to `entity_lookup` for exact single-field lookup. No new tool - surface count unchanged. Closes #339.
- **Fix startup warning `mcp.resource_cache_ttl_seconds overlay-only resolve failed: PostgreSQL pool is not initialized`:** `register_resources(mcp)` runs at MCP module-import time (before `main()` starts the PG pool), and previously called `get_cache()` eagerly - resolving the resource-cache TTL overlay against an uninitialised pool and logging a spurious warning on every startup. `get_cache()` is now resolved lazily INSIDE each of the 9 `odoo://` resource handlers (request time, pool up by then). `get_cache()` is idempotent (double-checked lock), so per-call cost is one `is None` check; behavior is identical at request time (TTL default 300s) and the overlay value is now honoured on first use. No tool/resource surface change (still 31 tools / 9 resources).
- **Mark `mcp.resource_cache_ttl_seconds` `requires_restart=True`:** the MCP resource `_CACHE` singleton is frozen at MCP process start, and the admin-settings PATCH runs in the SEPARATE webui process - so a TTL change cannot reach the live MCP cache without an MCP restart (cross-process live-invalidation is intentionally out of scope). The admin UI now surfaces an honest "requires MCP restart" hint instead of a misleading propagation ETA.
- **Patterns-only reseed no longer runs the full-schema index setup:** `seed_patterns._write_neo4j()` called `writer.setup_indexes()` (~33 `CREATE INDEX IF NOT EXISTS` across every node label) when a patterns reseed only needs the 3 `PatternExample` indexes. Added `Neo4jWriter.setup_pattern_indexes()`, which draws its statements from a shared `_PATTERN_EXAMPLE_INDEX_STATEMENTS` module constant that `setup_indexes()` also splices in - so the two paths cannot drift (a new PatternExample index updates both; guarded by a drift test). The full indexer (`pipeline.py`, `indexer/__main__.py`) still calls `setup_indexes()` for every index on a fresh DB - unchanged.
- **Filter expected Neo4j INFORMATION `IndexOrConstraintAlreadyExists` notifications on the WRITE path:** the neo4j 5.28.4 driver logs every DBMS notification via `neo4j.notifications`; an already-indexed DB returns one INFORMATION "already exists" notice per `CREATE INDEX IF NOT EXISTS`. The indexer/write-path drivers (`writer_neo4j.py`, `pipeline.py`, `pipeline_reembed.py`) now pass `notifications_min_severity=NotificationMinimumSeverity.WARNING` - a Bolt-level server-side filter (root cause, not a Python-logger silence). The MCP READ driver (`src/mcp/server.py`) is deliberately UNFILTERED so it keeps useful INFORMATION-level performance hints (e.g. cartesian product); genuine WARNING/ERROR notifications remain logged everywhere.
- **Raise the `neo4j` floor to `>=5.14`:** `NotificationMinimumSeverity` and the `notifications_min_severity` driver kwarg (above) were added in the neo4j Python driver 5.14.0. The previous `neo4j>=5.0,<6.0` range let a non-lockfile install resolve to 5.0-5.13.x and crash at import; the floor is now `>=5.14,<6.0` (`uv.lock` re-locked; resolved version unchanged at 5.28.4). Also synced the `get_cache()`/`reset_cache()` docstrings to the new restart semantics.
- **Bootstrap converges catalogue METADATA to existing rows - owner-only (B3-root, Option B):** `register_settings_idempotent()` seeded `app_settings` with `ON CONFLICT ... DO NOTHING`, so a change to a setting's REGISTRY METADATA (e.g. flipping `requires_restart=True` for `mcp.resource_cache_ttl_seconds`, above) never reached deployments that already had the row - the metadata was frozen at first bootstrap and required a manual `UPDATE`. The function now takes a `converge_metadata` flag: `False` (default) keeps the original safe `DO NOTHING` (insert-missing-only); `True` switches to `DO UPDATE SET` that re-syncs exactly the 8 registry-derived metadata columns (`category`, `data_type`, `validation_json`, `default_value`, `requires_restart`, `requires_reseed`, `is_secret`, `description`) from the catalogue. Only the **webui** process (owner DSN) passes `converge_metadata=True`, because the admin settings LIST grid (`GET /api/admin/settings`) is the *sole* consumer of the DB-row metadata columns (for display); the **MCP** process reads only `value_json` (missing rows fall back to the in-process registry) and stays `converge_metadata=False`. The admin-set `value_json` is NEVER in the SET list, so an operator's tuned value is always preserved (ADR-0042: admin PATCH wins); `updated_at`/`updated_by`/`change_reason` and the identity columns are left untouched (a metadata convergence is a system op, not a user edit). Insert-vs-update counting is honest in both modes (`RETURNING (xmax = 0)` for converge, `rowcount` for DO NOTHING); the return value stays "rows newly inserted" and the startup log reports the mode + counts. `signup.enabled`'s env-seed-on-fresh-install behavior is unchanged (neither mode touches `value_json`). **No migration and no privilege change:** because only the owner converges, `osm_reader` keeps its existing SELECT+INSERT on `app_settings` and is deliberately granted NO UPDATE (least privilege - the public-facing read tier can never mutate settings).
- **Fixed: `--geoip-db` incorrectly marked deprecated for v8-v16:** the #338 backfill flagged `--geoip-db` as `status="deprecated"` with `replacement_flag_name="--geoip-city-db"` across ALL of v8-v18, but `--geoip-city-db` only exists from v17 onward (v17/v18 `config.py` declare `add_option("--geoip-city-db", "--geoip-db", ...)`, making `--geoip-db` an alias). In v8-v16 `--geoip-db` is the sole, live primary geoip database flag. Corrected `cli_flags_8.0.json`..`cli_flags_16.0.json` to `status="stable"` with `replacement_flag_name=null`; v17/v18 keep the deprecated-alias marking (already correct), and v19 is unchanged. Source-verified per version against `odoo{N}/.../tools/config.py`; new red-green tests in `test_spec_data_cli_flags_curated.py` pin the per-version status. No tool/resource surface change (still 31 tools / 9 resources).

## [0.17.1] - 2026-06-20 - Full v19 CLI flag index + i18n/db/module subcommands

- **Full v19 CLI flag index (#336):** indexed all Odoo v19 CLI commands and flags that were previously missing from OSM. Coverage now includes all 13 sub-actions across the 3 subparser commands (db: init/load/dump/duplicate/rename/drop; i18n: import/export/loadlang; module: install/upgrade/uninstall/force-demo), 10 non-subparser commands (scaffold/shell/start/cloc/deploy/populate/neutralize/obfuscate/upgrade_code/genproxytoken), and 7 server drift flags (--workers, --limit-memory-hard, --limit-memory-hard-gevent, --limit-memory-soft-gevent, --limit-request, --limit-time-cpu, --geoip-city-db). Total: ~99 new flag entries. Stale `tsconfig` command removed from v19 (file removed in v19 Odoo source).
- **Subparser compound-name convention:** sub-actions stored as CLICommand/CLIFlag nodes with compound command_name containing a space (e.g. `"db init"`, `"i18n export"`, `"module upgrade"`), matching the actual CLI syntax. Shared flags (e.g. `--config`, `--database`) stored under the parent command name; sub-action-specific flags under the compound name. No schema change (command_name is the existing MERGE key discriminator).
- **cli_help lists sub-commands (#336):** `cli_help(command='db')` (and i18n, module) now shows shared flags PLUS a `Sub-commands (N): ...` tree branch listing all compound sub-commands, plus a tip to call `cli_help('db init', ...)` for sub-command-specific flags. No output change for non-subparser commands or compound-name lookups.
- **v18 i18n flag deprecation markers:** 4 i18n flags removed from v19 server (`--i18n-export`, `--i18n-import`, `--language`, `--modules`) now carry `status: "deprecated"` and `replacement_flag_name` pointing to the equivalent v19 subcommand in cli_flags_18.0.json.
- **model_inspect / entity_lookup cross-link doc (#336):** `model_inspect` SKIP-when section now cross-links to `entity_lookup(kind='field', model=..., field=<exact_name>)` for single-field narrowing after `method='fields'` returns too many rows. `entity_lookup` TRIGGER section adds the symmetric pointer. No tool surface change (31/9 unchanged).

## [0.17.0] - 2026-06-19 - Persist pattern category + fix CHANGELOG drift

- **Persist pattern `category` end-to-end (#331):** the `patterns.json` column was a static hardcoded label only at seed time; now `category` is a real PostgreSQL column on patterns table (migration 0002) + a Neo4j PatternExample property set on each reseed (MERGE key remains `{pattern_id}` only). Canonical SHA -> one-time global reseed. After deploy, run `python ops/backfill_patterns.py` once to populate the `patterns.category` column (idempotent); subsequent seed cycles auto-reseed Neo4j/pgvector when the canonical SHA changes. `suggest_pattern` reads the live `category` property (no longer prefix-`test-` hack). Admin patterns API + UI filter by category; all 8 test + 121 production patterns now discoverable by category. Closes #331.
- **Fixed CHANGELOG `[0.15.0]` test-pattern id drift (Item 2 of #331):** corrected `[0.15.0]` bullet "Pattern catalogue (WI-2)" to list the 8 correct pattern ids: test-transaction-savepoint-v16plus, test-savepointcase-v8-v15, test-computed-field, test-access-rights, test-multicompany-constraint, test-httpcase-tour-qunit-v17, test-httpcase-tour-hoot-v18, test-form-onchange (was listing invalid ids from draft).

## [0.16.0] - 2026-06-19 - Seed test-writing patterns + version-range correctness + fastmcp v3

- **Seed 8 test-writing patterns (#329):** the `test-*` patterns (`category='test'`) are now seeded into the index and queryable via `suggest_pattern(category='test')`; previously the catalogue returned an empty "No patterns found" message because the rows existed in `patterns.json` but were never seeded into Neo4j/pgvector.
- **Honor `odoo_version_max` (#329):** `suggest_pattern` now honors the upper version bound end-to-end, so it no longer suggests SavepointCase (`test-savepointcase-v8-v15`) for v16+ - the version filter compares numerically against both `odoo_version_min` and `odoo_version_max`.
- **Narrow pattern pollution guard (#329):** the seed pollution guard now permits sanctioned production `test-*` patterns (those with `category='test'` in `patterns.json`) while still rejecting `t-`/`snap-`/`pipeline-seed-` prefixes and non-sanctioned `test-*` ids.
- **fastmcp v2 -> v3 migration (#324):** upgraded fastmcp dependency to v3; closes 3 Dependabot security alerts. v3 decorator returns the original function unchanged (no `.fn` indirection on module-level names), removing the `_tool_manager`/`_resource_manager`/`_deprecated_settings` private attributes. `on_duplicate="replace"` explicit (v3 default resolves to "warn" via `on_duplicate or "warn"`). Tool surface unchanged: 31 tools, 9 resources.
- **CI site-tests vitest drift-guard (#325):** added `vitest-drift-guard` CI job that runs `pnpm test` in `site/` on every push; catches constants.ts/tools-data.ts drift between server surface and site copy without a full build.

## [0.15.0] — 2026-06-18 — Test surface indexing: 6 new MCP tools + 2 resources

- **Test-surface index (WI-1..5 complete):** indexes automated-test metadata across Odoo v8-v19 as a Neo4j graph layer parallel to the C1 production model schema. Four new node labels (`TestClass`, `TestMethod`, `TestHelper`, `JsTestSuite`) with MERGE keys: TestClass = (name, module, file_path, repo, odoo_version) [5-part, repo added by Defect-H fix for cross-repo dedup; file-scoped, not module-scoped; two TestSaleCommon in sale v17 are distinct nodes]; TestMethod = (name, test_class, module, file_path, odoo_version); TestHelper = (name, module, odoo_version) with framework sentinel module='@framework' for odoo/tests base classes; JsTestSuite = (file_path, module, odoo_version) [file-grained, no JS->Model coverage edges due to hand-rolled mock models in Hoot v18+]. Six edge types: INHERITS_TEST (MRO-ordered), BELONGS_TO_TEST, COVERS_MODEL/COVERS_FIELD/COVERS_METHOD (via in {setup,assert,body}, targets is_definition nodes per ADR-0048), TESTS_TOUR. Three new pgvector chunk_types (TEXT column, zero migration): test_class, test_method, js_test.
- **6 new MCP tools (25 -> 31):** `find_test_examples` (semantic test search, returns test chunks only), `tests_covering` (COVERS_* edge traversal), `test_class_inspect` (class/helper inspection tree), `test_base_classes` (framework base menu + cr.commit() FORBIDDEN contract), `test_coverage_audit` (unreferenced field/method audit), `js_test_inspect` (Hoot/QUnit/tour map per module). All ADR-0023 tree grammar, English-only, mandatory Next: footer, odoo_version with active-version default.
- **2 new MCP resources (7 -> 9):** `odoo://{version}/test/{module}/{class_name}` (test class definition + inheritance + methods), `odoo://{version}/testcoverage/{model}` (test coverage audit by model). LRU 1000 / 300s TTL / per-tenant keyed like existing resources.
- **Indexer pipeline (WI-1):** era2 AST + era1 regex degraded parser for Python test classes (parser_test.py); ordered + qualified base-class helper (HIGH-1 debate fix); @tagged/@standalone decorator extraction; self.env['model'] subscript def-use pass for field-level coverage precision; asserts_count counter; TestHelper framework-base seeding into odoo/tests walk per version; writer batches + reconcile passes (reconcile_test_inherits / reconcile_test_coverage / finalize is_helper); --full stale-GC for test nodes. Zero DB migration.
- **Pattern catalogue (WI-2):** 8 test-writing patterns seeded into patterns.json with test category: test-transaction-savepoint-v16plus, test-savepointcase-v8-v15, test-computed-field, test-access-rights, test-multicompany-constraint, test-httpcase-tour-qunit-v17, test-httpcase-tour-hoot-v18, test-form-onchange, all with "no cr.commit()" gotcha prominence. _SeedMeta sha256 update auto-reseeds changed patterns.
- **JavaScript test indexing (WI-3):** JsTestSuite extraction for Hoot (@odoo/hoot -> framework='hoot'), QUnit (QUnit. -> framework='qunit'), web_tour.tour (framework='tour'); per-file describe/test titles, tags, mounts, mock_models (raw, separated from edge emission). TESTS_TOUR edge targets web_tour.tours registry entries best-effort. File-level granularity only — no JS method nodes, no intra-file decomposition.
- **Tool contract hardening:** tool examples regenerated from real extracted data (WI-4 pending live v17 re-index for fresh examples; marked [illustrative shape] until then). test_base_classes always outputs cr.commit() FORBIDDEN rule (PP3 contract). test_coverage_audit lists % coverage + static-mention caveat. tests_covering groups results by via type (assert/setup/body). Concurrent subagents: pass odoo_version explicitly to avoid session pin race.
- **Incremental indexer:** `reconcile_test_inherits` / `reconcile_test_coverage` / finalize `is_helper` run VERSION-WIDE (not gated by "repo changed") next to reconcile_same_name_inherits. Stale test-node GC integrated into --full path. Multi-version incremental safe via version-keyed MERGE.
- **Site/schema sync:** `site/src/lib/constants.ts` TOOL_COUNT=31, RESOURCE_COUNT=9, SITE_VERSION=0.15.0 (test_tool_count_sync.py enforces). ADR-0051 documents C1 test-index schema, node/edge topology, merge keys (CRITICAL-1: 5-part TestClass key including repo), is_definition ranking rule for COVERS_*, era1 degraded path, framework sentinel, static-reference semantics, zero migration. ADR INDEX appended.
- **Review-fix round (PR #323 post-review):** COVERS_METHOD edges now emitted in reconcile_test_coverage (were declared but never written — tests_covering(method=...) always returned empty); gc_stale_test_nodes scoped per-repo (multi-repo profiles were cross-deleting same-named-module test nodes); incremental file-level prune restricted to re-parsed modules only (no false deletions on unchanged modules); Neo4j session leak in _list_test_classes_for_module closed; OrmQueryTimeout propagates to @offload_neo4j for metric + degraded body (was swallowed, causing false empty results); via='body' coverage rendered in tests_covering output (was computed but never emitted); full Vietnamese diacritics added to 4 tool TRIGGER blocks; _reraise_timeout=True on both new resource renderers (no-poison cache contract, ADR-0030); ADR-0051 amended to document repo in TestClass/TestMethod schema (5-part key).
- **Test: deterministic config test (PR #323 post-review):** `test_get_driver_reads_neo4j_uri_from_config` made isolation-safe via monkeypatch of `_version_checked` (was leaking state from prior test + failing outside CI on AttributeError).

## [0.14.2] — 2026-06-13 — Parser era2 fallback + base-class recognition (#285)

**Fixed:** `parser_python.py` era2 path silently dropped an entire file when Python-3 `ast.parse` raised `SyntaxError` (residual Python-2 idioms in forked v10 source), causing core models (incl `res.users`) on Odoo 10.0 to lose their `base` definition node and mis-resolve "Defined in" (#285). The parser now falls back to the text-regex extractor on `SyntaxError` for all versions, with WARNING/ERROR logging instead of a silent drop.

**Fixed:** `_parse_class` now recognises models whose base class is a same-file local class (e.g. `cash.box.in`/`cash.box.out`), gated on an explicit `_name`/`_inherit`.

**Note:** Requires a `--full` re-index of v10 profiles to populate the recovered definition nodes (additive; no migration).

## [0.14.1] — 2026-06-13 — Read-side timeout hardening (#287 complete) + odoo-ai-agents plugin rename + landing page

- **PR-1 (#289):** systemic ADR-0023 contract hardening across the highest-traffic
  read surface. New pool-less `@offload_neo4j` decorator (catch `OrmQueryTimeout` →
  emit `_metric_nonorm_query_timeout` once in-thread → return `exc.user_message`,
  never a FastMCP protocol `isError`). Bare `session.run()` Neo4j reads in
  `model_inspect` (views/extenders/`_resolve_field` primary), `describe_module`,
  `module_inspect` (owl/qweb/js + the `DEPENDS_ON*1..20` dep-closure, now bounded),
  `profile_inspect`, and `entity_lookup` (view) routed through `_data_bounded`/
  `_single_bounded` (30s per-query bound + `ClientError`→`OrmQueryTimeout`
  conversion). Fixed the `_list_fields` magic-dedup **RAW-ESCAPE** pair (the
  #284/#286-class bug missed in the adjacent block). All 7 `odoo://` resources
  unified to the model-resource contract: a transient timeout is **never cached**
  (was poisoning the LRU for the full 300s TTL) → caught at the handler → metric
  once → clean degraded body. Read-side only: no migration, no deps, wire contract
  unchanged (25 tools / 7 resources).
- **PR-2 (#287, ec503de + 5d6fe5f + c1e32c8):** bound + catch `OrmQueryTimeout`
  across the remaining 9 PURE spec/lint/cli/pattern/style read tools
  (`lookup_core_api`, `api_version_diff`, `find_deprecated_usage`, `lint_check`,
  `cli_help`, `check_module_exists`, `find_override_point`, `resolve_stylesheet`,
  `list_available_versions`) + `set_active_version` (mutating; was swallowing
  timeouts silently) + `resources_index` discovery reads. Three async EMBED tools
  (`suggest_pattern` / `find_examples` / `find_style_override`) catch
  `OrmQueryTimeout` inline (no `@offload_neo4j` backstop on the async path) for
  both the main query and version-resolution (Tier-3 `_latest_version()`) — the
  latter was a blind spot: explicit-version tests short-circuit Tier-1 and never
  touched Neo4j, so the resolution read sat unguarded despite a deliberate
  timeout-harness suite. De-duped `_lookup_core_api` via `_fetch_core_symbol`.
  Structural guard (`tests/test_resolve_timeout_guard.py`, AST-level, per-read)
  + Tier-3 end-to-end coverage (`version='auto'` without `_resolve_version` stub)
  close the blind-spot class for future tools.
- **PR-3 (#287, a7a61cd — Closes #287):** metric uniformity M1–M4 — the four
  tool-path timeouts in `_resolve_field` (inherited-fallback), `_resolve_method`,
  `_list_fields`, and `_list_methods` that returned a clean string without counting
  now emit `nonorm_query_timeout_total{tool="model_inspect"}` exactly once (M1/M2
  placed after `if _reraise_timeout: raise` to avoid double-count with the resource
  path). All 7 `odoo://` resource handlers' identical try/except backstop collapsed
  into `_serve_resource_with_metric()` helper. Repeated two-line inline catch body
  across 3 EMBED tools + `set_active_version` consolidated into
  `_nonorm_timeout_response(exc, tool)` (handler preserved verbatim so the
  structural guard still sees a timeout-catching try). ADR-0050 documents the full
  read-side timeout-hardening pattern: 4 `@offload*` decorator variants, decorator
  + `_data_bounded`/`_single_bounded` division of labour, resource
  `_reraise_timeout` anti-poison, `nonorm_query_timeout_total{tool}` metric SSOT.
- **Refactor wave (no behavior change):** `server.py` god-file split into
  `src/mcp/tools/*` (ORM, stylesheet, spec, inspect/session, discovery, guidance)
  + `listings.py` / `describe.py`; `auth_registry` → `src/db/auth/*` +
  `auth_plans.py`; indexer pipeline/writer split by node-type (B4–B7); `cli` →
  `src/cli_commands/*`; `repos.py` → `repos_profiles` / `crud` / `indexing`; Era1
  text-parser extracted to `parser_python_era1.py`; cold-import safety guards +
  re-export-shim removal codemod. Tool count unchanged (25 tools / 7 resources).
- **odoo-ai-agents (#291):** plugin renamed `odoo-semantic-skills` → `odoo-ai-agents`
  across site, README, CONTRIBUTING, deploy docs, and `/install` static page.
  New `/odoo-ai-agents` landing page (Astro prerender): full-width BPMN delivery
  pipeline hero, 7 agents / 41 skills / 9 commands / 9 personas stats, comparison
  table, FAQ; bespoke 1200×630 OG card (satori + `@resvg/resvg-js`); self-hosted
  Montserrat fonts; 3 JSON-LD schemas (SoftwareApplication + FAQPage +
  BreadcrumbList). SEO/GEO: nav entry, `/tools` Agent-Team section, `llms.txt` +
  `robots.txt` AI-crawler allow, sitemap fixed-constant `lastmod`. Capability
  counts (41 skills / 7 agents / 9 commands) drift-guarded by test.
- **CI hardening:** nightly-smoke `smoke-real-odoo-17` — escape `$v` shell variable
  + retarget ORM imports post-refactor (#292/#307, #308); report-failure job now
  gated on `github.event_name == 'schedule'` so manual `workflow_dispatch` runs no
  longer auto-file spurious issues.
- **Test-infra (pre-deploy hardening):** `make test-integration` now creates an
  ephemeral per-run Postgres DB (`osm_test_<uuid>`) via `PG_ADMIN_DSN`, migrated
  and dropped in `try/finally` — eliminates the prior `DROP CASCADE` data-loss
  risk on prod DSN. 14 PG-marked test files routed to the shared ephemeral DSN.
  CI supplies `PG_ADMIN_DSN`; ADR-0040 amendment 3.

## [0.14.0] — 2026-06-11 — Billing P1 + Admin Settings + embedding provider + auth unify + ORM/lint/session hardening

### Known caveats

- **Concurrent same-session subagents share one profile pin (last-write-wins).** When two
  subagents run under the same `mcp-session-id` and both omit `profile_name`, they share a single
  pin slot - the last `set_active_profile` call wins. This is authz-safe: the ADR-0034 tenant
  choke re-validates the pinned profile at read time (narrowing-only, fail-closed - a stale or
  wrong pin can only narrow the visible set, never widen access or cross a tenant boundary). To
  disambiguate, pass `profile_name` explicitly on each call. See ADR-0029 Amendment (#274).

- **`context_id` per-call pin keying (issue #279 Option D) closed WONTFIX.** Keying the session
  pin by `(api_key_id, mcp_session_id, context_id)` was evaluated and declined: version race is
  already fully fixed by `RequiredOdooVersion` hard-require (WI-4); profile race is authz-safe
  (ADR-0034 fail-closed); no customer signal; MCP protocol has no per-call header mechanism to
  deliver `context_id` from an LLM subagent without adding it as a tool parameter (schema noise on
  all 20 version-required tools). Re-open triggers: (1) customer bug report of concurrent same-session profile
  bleed, (2) roadmap multi-subagent isolated-profile feature, (3) MCP protocol adds native
  `_meta.context_id`. See ADR-0029 Amendment (#279).

### Fixed - Read-side symmetry: inherited field/method listing (ADR-0048 read-side amendment + ADR-0023 §D)

Read-side asymmetry eliminated: `model_inspect(method='fields')`, `entity_lookup(kind='field')`,
`model_inspect(method='methods')`, and `find_override_point` now traverse the inheritance graph
using the same per-hop name-dedup depth-3 shape that `_lookup_field` (orm.py) established in
ADR-0048 D2 — FIELDS over `INHERITS|DELEGATES_TO`, METHODS over `INHERITS` only (`_inherits`
delegation never carries methods; see the method-semantics correction below). Previously, only
the four ORM-validation tools (`resolve_orm_chain` /
`validate_domain` / `validate_depends` / `validate_relation`) could see inherited fields;
list and detail tools returned "not found" for the same entities. Tool count stays **25**.
No Postgres migration. No reindex.

#### Root cause

`_list_fields`, `_resolve_field`, `_list_methods`, `_resolve_method` used flat exact-match
queries (`MATCH (f:Field {model: $m})`) that could not cross INHERITS edges. Fields and
methods indexed under a mixin ancestor (e.g., `Field.model='abstract.approval.request.fields'`)
were invisible to list/detail tools on the child model, while `resolve_orm_chain` on the same
child resolved the same field correctly via BFS.

#### Fixes

- **Field listing** (`_list_fields`): now gathers own fields (depth 0) + ancestor fields (depth
  1-3 via INHERITS|DELEGATES_TO) using the per-hop prune+aggregate shape. Field-name dedup:
  child version shadows mixin version (depth-first, nearest ancestor wins). Count query uses
  the same traversal + `count(DISTINCT fname)` so the "Showing X of N" total matches the
  paginated rows.
- **Field detail** (`_resolve_field`): exact-match fast path retained for native fields (no
  latency regression). On a MISS, a full-record inherited-fallback query runs over the same
  depth-3 ancestor set and returns the nearest ancestor's field record. `_lookup_field` (orm.py)
  is NOT modified - its mhín return set is kept for the four ORM tools.
- **Method listing + detail** (`_list_methods`, `_resolve_method`): the same per-hop name-dedup
  depth-3 shape is applied, but over `INHERITS` ONLY (see method-semantics correction below —
  `_inherits` delegation never carries methods). `find_override_point` resolves via
  `_resolve_method` and inherits the fix.
- **Summary count** (`model_inspect(method='summary')`): `Fields: N` and `Methods: N` counts
  are now INHERITS-aware. Before this fix, summary could report "Fields: 150" while the
  paginated list yielded ~263 rows (150 own + 113 inherited).
- **DELEGATES_TO included**: fields exposed through `_inherits` delegation are visible in both
  list and detail, matching the behavior of the four ORM-validation tools (full symmetry).
- **Provenance labels** (ADR-0023 §D): list rows append ` | inherited from <owner>` (INHERITS)
  or ` | delegated via <field> from <owner> (separate table, fields-only)` (DELEGATES_TO) for
  non-own entities. Detail trees add a `├─ Inherited from:` / `├─ Delegated via ... :` branch
  before `Declared in:`. Own fields/methods carry no provenance token (backward-compatible).

#### Method-semantics correction (GAP-1/2/3 + GAP-5, 2026-06-11)

A follow-up review corrected the method path of the read-side amendment and tightened the
delegation provenance. The earlier draft described the method listing/detail as
"INHERITS|DELEGATES_TO-aware" — that was WRONG.

- **Methods are INHERITS-only — never delegated (GAP-1, critical correctness fix).** `_inherits`
  delegation gives the child the parent's FIELDS ONLY (related proxy on a separate table);
  methods are NEVER forwarded (unanimous Odoo v8→v19; v9 core `orm.rst:942-943`). The method
  helpers (`_list_methods_with_inherited` / `_count_methods_with_inherited` /
  `_resolve_method_inherited`) now traverse a dedicated INHERITS-only prologue
  (`_ancestor_tagged_prologue("INHERITS")`); the field helpers keep `INHERITS|DELEGATES_TO`.
  Before the fix, e.g. `model_inspect(methods, res.users)` would have advertised every
  `res.partner` method (`message_post`, …) as inherited on `res.users` — active misinformation.
  An inherited method row can only read `inherited from <owner>`, never `delegated`.
- **`(*)` override marker now covers inherited methods (GAP-2).** The marker is computed per
  `(method_name, owner_model)` over the INHERITS-only ancestor set, so an inherited method
  overridden in ≥2 modules on its OWNER mixin is correctly marked in the child listing (it was
  previously counted only on the child model → never marked).
- **Inherited method detail shows the REAL override chain (GAP-3).** `_render_inherited_method`
  previously printed a hardcoded `Override chain (1)` (owner module only). It now renders the
  full multi-module override chain on the owner model using the same ADR-0013 5-tier ranking as
  own methods (extracted to the shared `_method_override_chain` helper).
- **Delegation provenance is now unambiguous (GAP-5).** Delegated field rows and detail append
  `(separate table, fields-only)` to the `delegated via <fk> from <owner>` label so an AI client
  understands the field lives in the owner's separate table and that delegation carries fields,
  not methods.

#### Behavior changes (flagged)

- `entity_lookup(kind='field', ...)` and `model_inspect(method='fields', ...)` on a model
  with mixin ancestors now return fields declared on those ancestors. Clients that hard-matched
  the "not found" string to conclude field absence will see different behavior - prior behavior
  was a false negative (the field IS part of Odoo's effective schema for the model).
- Summary `Fields: N` / `Methods: N` counts increase to include inherited entities. This is
  a correction, not a regression.
- DELEGATES_TO field listing is a semantic expansion (consistent with ORM-validation tools;
  provenance label distinguishes it from INHERITS).

#### Code-review hardening (review #283, 2026-06-11)

Six review findings on PR #283 closed without changing read semantics. Tool count stays **25**;
no migration; no reindex. See ADR-0048 amendment item 8.

- **`_method_override_chain` is now bounded (availability — same class as #273/#276).** It ran a
  raw unbounded `session.run(...)` (no `_bounded()`, no tx-timeout mapping) and is called up to 2×
  per inherited-method resolve, so on a dense graph it could hang. It is now wrapped in `_bounded()`
  and maps a transaction-timeout `ClientError` to `OrmQueryTimeout`. Its callers `_resolve_method`
  (own + inherited fallback) and `_resolve_field` (inherited fallback) catch `OrmQueryTimeout` and
  return its `user_message` as a clean ADR-0023 string — `model_inspect` / `entity_lookup` wrap
  these in plain `@offload`, which does not catch the timeout, so an uncaught raise would otherwise
  be a protocol-level 500.
- **Magic-field dedup in `_list_fields` no longer crashes on a dense graph.** The hand-rolled 3-hop
  BFS (bounded but with no `try/except`) now reuses the shared `_ancestor_owner_names` helper
  (orm.py, same prologue + `_bounded` + `ClientError → OrmQueryTimeout`) and degrades to a flat
  own-model magic dedup on timeout instead of crashing the whole list.
- **Inherited field/method detail next-step hints now target the OWNER model.** `impact_analysis`,
  `find_override_point` and `find_examples` hints on an inherited entity were keyed by the CHILD
  model; the entity NODE lives on the owner, so `impact_analysis` returned an empty blast radius
  and misled the agent into "no impact". The hints are now keyed by the owner.
- **De-duplication (boil-the-lake):** the list-row provenance wording is now a single
  `_provenance_token` helper (SSOT for `_fmt_field_row` + `_fmt_method`, grammar unchanged), and the
  duplicate `_edition_rank_cypher` in `server.py` was removed in favour of importing the `orm.py`
  SSOT copy.
- **Comment correctness:** the `_list_methods` traversal comment now correctly states INHERITS-only
  (it had a copy-pasted `INHERITS|DELEGATES_TO`), guarding the GAP-1 invariant.

### Fixed — ORM tools hang on dense inheritance + lint_check false-green (#271 #273, ADR-0048)

Two production issues fixed in one wave (10 work items + PR #275 review-round-3 fixes). Tool count
**stays 25**. No Postgres migration. Behavior changes flagged below.

#### Root causes

- **#273:** Three-layered: (1) writer created K×(K-1) same-name INHERITS mesh (~256k edges/version
  17.0); (2) ORM read used VLP `*1..3` anchored on all-K copies + ORDER BY before LIMIT, forcing
  86M path enumeration; (3) no timeout at any level - 11 zombie transactions ran 19-24h on prod.
- **#271:** Token-overlap matcher structurally cannot fire on SQL injection rules (W8140/E8501) -
  security vocabulary never appears in violation code. Secondary bug: empty-index returned silent
  false-green instead of a disclosure warning.

#### Fixes

- **Writer (ADR-0048 D1):** same-name INHERITS writer W1 now requires `tip.is_definition=true`.
  Topology changes from K² to K×D (D=1 in practice). Post-pass reconciliation at end of each
  `index_profile` (hoisted from `index_repo` - once per version after all repos complete; cut cost
  by R×) fills cross-repo write-order gaps (idempotent, version-scoped).
- **ORM read (ADR-0048 D2/D3, r3 CRITICAL-1):** `_lookup_field` step-3 and `validate_relation`
  5-hop chain replaced with per-hop name-dedup shape. Two structural fixes over the first cut
  (empirically proven necessary - prod measured 12.6s..TIMEOUT on un-cleaned K² mesh):
  (1) prune same-name DURING expansion (`h1.name <> $mn`, `h2.name <> pn1`, ...) so the BFS
  never re-enters the mesh; (2) aggregate to a SINGLE ROW before each subsequent hop via flat
  OPTIONAL MATCH + `WITH collect(DISTINCT ...)` so each hop runs exactly once regardless of K.
  Measured on K=120 un-cleaned mesh: 443ms (_lookup_field) / 109ms (validate_relation MISMATCH).
  Depth-first semantics are now formal contract (nearest ancestor wins; alphabetical module tiebreak
  at same depth). Per-hop `unresolved` filter tightened deliberately. CALL subquery shape removed
  (also eliminates Neo4j 5.26 `CALL { WITH }` deprecation).
- **Timeouts (ADR-0048 D7):** `neo4j.Query(text, timeout=NEO4J_QUERY_TIMEOUT_SECONDS)` wraps all
  5 ORM read call-sites (default 30s). `OrmQueryTimeout` exception surfaces structured English
  error, no Cypher leaked. Thread-held `threading.BoundedSemaphore(ORM_QUERY_MAX_CONCURRENCY)`
  (default 8) wraps 4 ORM tool wrappers via `offload_bounded` decorator; acquire/release run
  INSIDE the worker thread (slot tied to thread lifetime, not coroutine cancellation - prevents
  the #276 pool-drain pattern). Fast-reject `OrmOverloaded` returns a plain string (ADR-0023
  uniform posture, never `isError=true`). Cancel-path metrics increment in-thread even when
  coroutine is cancelled. `_validate_orm_env()` fail-fast at startup: `SystemExit` on
  `NEO4J_QUERY_TIMEOUT_SECONDS <= 0`, `ORM_QUERY_MAX_CONCURRENCY <= 0`, or
  `ORM_SLOT_ACQUIRE_TIMEOUT >= NEO4J_QUERY_TIMEOUT_SECONDS`. `ORM_QUERY_MAX_CONCURRENCY` and
  `ORM_SLOT_ACQUIRE_TIMEOUT` moved to `src/constants.py` (SSOT per ADR-0048 D7 amendment).
- **Lint data (#271):** `code_pattern` (regex string | null) added to `LintRuleInfo` and all 12
  `lint_rules_*.json` files. 178 total patterns (security group 100% covered). A
  `_apply_code_patterns_overlay` post-pass patches patterns onto ALL rules after the merge loop,
  ensuring static JSON patterns propagate even to live-parse rule winners (first-write-wins dedup
  order confirmed by a real-merge-order test that locks both the live-parse win AND the overlay
  supply). Cross-version consistency enforced (same rule_id = same pattern across all versions).
  W8140/E8501 tuple interpolation form `execute("... %s" % (val,))` now fires - the `(?!\()` lookahead
  that blocked it has been removed from all 12 files. W8178 multi-line false-positive fixed (requires
  `)` on the same line now).
- **Lint matcher (#271, ADR-0048 D9):** pattern-first per-line `re.search` (V0.5 hybrid). Each
  violation labeled `[pattern]` or `[fuzzy]`. Banner updated to "Hybrid matcher (V0.5)".
- **3-tier disclosure (ADR-0048 D9, r3 HIGH #1):**
  - Tier-1a: `rules == []` alone triggers hard "NOT a clean bill of health" (silent false-green
    eliminated).
  - Tier-1b (NEW): `rules present + curate_status is None` (crash between `write_lint_rules` and
    `write_spec_metadata` sessions, or pre-SpecMetadata index) runs the matcher AND prepends a
    distinct soft banner "curation status unknown ... results may be incomplete".
  - Tier-2: `curate_status == 'pending'` with rules present - soft "limited results" banner.
  - Tier-3: `curate_status == 'complete'` - normal output, no banner.
- **Cleanup script:** `ops/cleanup_same_name_inherits_mesh.cypher` - 2-step batched via an OUTER
  driving `MATCH` + `CALL { WITH <row> ... } IN TRANSACTIONS OF 10000 ROWS` (backfill MERGE + delete
  ~1.1M same-name non-definition edges). Full reindex does NOT auto-clean (writer is additive MERGE).
  Requires backup bundle (ADR-0018) before running. Note: OUTER tx of `CALL IN TRANSACTIONS` is
  subject to `db.transaction.timeout` (verified Neo4j 5.26.25); for a full ~1.1M-edge run raise or
  disable the timeout first (script header Option A). Cleanup is a post-deploy ops step (not a
  safety prerequisite - per-hop pruning makes new code safe on old data).
- **Batched repo delete (#273):** `delete_modules_scoped` now uses `CALL {} IN TRANSACTIONS OF
  10000 ROWS` for child + Module deletion (was a single transaction). Same outer-tx timeout caveat
  documented in its docstring.
- **Metrics:** `orm_query_timeout_total{tool}` + `orm_overloaded_total{tool}` counters added to
  `/metrics` Prometheus endpoint. Both increment in-thread regardless of coroutine cancellation.
- **`_validate_depends` SSOT fix (MED #5):** last inline copy of the ADR-0034 tenant-choke predicate
  replaced with `_scope_pred("mth")` call. All 5 orm.py read call-sites now use the shared helper.
- **ORM tool docstrings (HIGH #6):** depth-first shadowing sentence added to all 4 ORM tool
  docstrings visible to MCP clients.
- **`limit_concurrency` formula:** headroom formula now accounts for both `EMBEDDER_MAX_CONCURRENCY`
  and `ORM_QUERY_MAX_CONCURRENCY`.
- **CSP (hCaptcha):** allow `https://hcaptcha.com https://*.hcaptcha.com` in `connect-src`, `script-src`, and `frame-src` so the rotating hCaptcha asset subdomains (`*.w.hcaptcha.com`, e.g. `logo.png`) stop tripping CSP on `/signup`. Pinned subdomains break per hCaptcha's CSP docs. Updated in Astro middleware + nginx + Caddy templates; `test_csp_headers.py` + `test_nginx_csp_ga_sync.py` updated. `Caddyfile.example` brought to GA-origin parity with nginx (was missing `https://www.googletagmanager.com` in script-src and `https://www.google-analytics.com https://www.googletagmanager.com` in connect-src); drift-guard tests added for Caddy GA/hCaptcha origins and middleware hCaptcha wildcards.

#### Behavior changes (flagged)

- `resolve_orm_chain` field resolution: depth-first (nearest ancestor) instead of alphabetical
  across all paths. Differs only when same field name exists at different inheritance depths with
  different types.
- Per-hop unresolved filter: paths through `__unresolved__` intermediate nodes are no longer
  traversed (to be verified during Wave 0 ops, expected 0 such paths in production data - not yet
  counted at the time of this PR).
- Lint: banner wording "V0 fuzzy" to "Hybrid matcher (V0.5)"; violation lines include
  `[pattern]`/`[fuzzy]` label. Empty-index now shows warning instead of empty tree.
- `OrmOverloaded` now surfaces as a plain string (was `isError=true`); slot release is now tied to
  thread completion (was coroutine cancellation).

#### Environment variables added

- `NEO4J_QUERY_TIMEOUT_SECONDS` (default `30`) - per-ORM-query driver timeout (in `src/constants.py`).
- `ORM_QUERY_MAX_CONCURRENCY` (default `8`) - semaphore cap for ORM tools (in `src/constants.py`).
- `ORM_SLOT_ACQUIRE_TIMEOUT` (default `5`) - fast-reject timeout for slot acquisition (in `src/constants.py`).
  All three fail-fast at startup if out-of-range (SystemExit). See `docs/operations/timeouts.md`.

#### Ops notes (see deploy runbook)

- **Wave 0 (before code deploy):** `CALL dbms.setConfigValue('db.transaction.timeout','600s')` +
  persist in `neo4j.conf` (NOT 60s - indexer has long-running transactions). Kill 11 zombie
  transactions. Create 2 indexes: `Model(name, odoo_version)` + `Field(model, odoo_version)`.
- **After deploy:** run `ops/cleanup_same_name_inherits_mesh.cypher` off-peak (backup ADR-0018
  first); run `index-core` for all 12 versions to populate `code_pattern` on LintRule nodes.
- **Prod smoke:** `resolve_orm_chain("product.product","categ_id","17.0")` < 5s;
  `validate_relation("sale.order","partner_id","res.partner","17.0")` < 5s (MISMATCH case: TIMEOUT
  before this fix, must now return in < 5s);
  lint SQL injection snippet with `[pattern]` W8140 hit; `/metrics` shows 2 new counter families.
- No Postgres migration. Tool count stays **25**.

---

### Fixed - `_resolve_model` INHERITS-heavy queries now bounded (#279 follow-up)

`_resolve_model` (the `model_inspect` summary path + the `odoo://{version}/model/{name}` resource)
ran its ranking and inheritance-parents queries under a bare `session.run()` with no per-query
timeout — only the 600s server-side `db.transaction.timeout` backstop, which on the #273 same-name
mesh let queries hang for 19-24h. Both queries are now wrapped by `neo4j.Query(timeout=
NEO4J_QUERY_TIMEOUT_SECONDS)` (via the shared `_data_bounded` helper). On timeout `OrmQueryTimeout`
is caught inside `_resolve_model` and returned as a clean English string (ADR-0023, no Cypher
leaked) so the plain-`@offload` callers never surface a raw `ClientError` as a protocol-level error.
Closes the last non-ORM hot-read-path gap from #273/#276 G5. No tool change, no migration. Tool
count stays **25**.

PR #284 review follow-up: the `odoo://{version}/model/{name}` resource caches `_resolve_model`'s
return value via `ResourceCache.get_or_compute`, which stores **unconditionally** — so the new
clean-string timeout return would have pinned a *transient* error body in the LRU for the full TTL
(a 30s blip → a 300s stale-error outage on that URI). Fixed by a keyword-only `_reraise_timeout`
on `_resolve_model`: the resource handler (`_render_model`) opts in so the `OrmQueryTimeout`
propagates and `_model_resource` renders it **uncached** (matching the sibling field/method
resolvers, which already raise on a DB error and are therefore never cached). The `model_inspect`
tool path keeps the default (clean string). Regression test `test_transient_timeout_is_not_cached`
verified red-before-green against reverting either half of the fix.

### Removed - retired dual-channel structured subsystem (#284, ADR-0028)

The 6 `_X_structured` helpers (`_resolve_model/field/method/view_structured`,
`_list_fields/methods_structured`) and their 6 `*Output` DTOs (`src/mcp/dto.py`) had zero production
callers after WI-5 (#261/#265) made every tool text-only (`output_schema=None`, no
`structuredContent`). They were physically removed, along with their dead-code-snapshot tests. The
live business invariants those tests touched - cross-tenant parent/view no-leak and
effective-readonly surfacing - stay protected by the LIVE text-path tests (`_resolve_model` /
`_resolve_view` / `_resolve_field` / `_list_fields`), per ETHOS #11 (tests protect behavior, not a
snapshot of a deleted helper). The `*Ref` composite-key DTOs and their tests are kept. No tool
change, no migration. Tool count stays **25**.

### Fixed - `_latest_version` tx-timeout no longer escapes `_resolve_model` (#284)

`_latest_version` (the implicit-version Tier-3 fallback) ran a bare `session.run().single()`. On the
`odoo_version='auto'`/`None` path it executes INSIDE `_resolve_model`'s try block (via
`_resolve_version` -> `resolve_version_v2`), so a tx-timeout `ClientError` ESCAPED the existing
`except OrmQueryTimeout` (ADR-0023 violation - a raw driver error surfaced to FastMCP). Fixed by
wrapping the query via `_single_bounded(...)` so a tx-timeout becomes `OrmQueryTimeout`, caught by
`_resolve_model` and rendered as a clean string. The query touches only Module nodes (no INHERITS
traversal) so a timeout is low-probability, but the conversion keeps the clean-text contract intact.
No other `_latest_version` caller breaks (they previously let a raw `ClientError` escape; they now
get the cleaner `OrmQueryTimeout`). No tool change, no migration.

### Fixed - odoo:// resource handlers offload off the event loop (#284, ADR-0046 class)

FastMCP 2.14.7 calls sync `@mcp.resource` handlers directly on the event loop thread, so a
cache-miss on a dense model blocked the loop for up to the per-query Neo4j timeout - the same
anti-pattern that caused the #227 wedge. All 7 resource handlers (model/field/method/module/view/
pattern/stylesheet) are now `async def` and offload the full resolve+cache+compute pipeline via a
shared `asyncio.to_thread` helper (`_serve_resource`). The in-memory LRU get/put semantics and the
`OrmQueryTimeout` uncached-surface (model) are preserved. A pure-unit test proves a slow render does
not block a concurrent loop task.

### Added - timeout metric on the `_resolve_model` data path (#284, ADR-0010/0046)

The `model_inspect` summary tool path and the `odoo://{version}/model/{name}` resource path can both
time out outside the bounded-offload pools, so their timeouts were invisible to ops. Each now records
`nonorm_query_timeout_total{tool="model_inspect"}` exactly once - the tool path in `_resolve_model`'s
`except` (non-reraise branch), the resource path in `_model_resource`'s `except` (the re-raise in
`_resolve_model` is intentionally UNCOUNTED to avoid double-count).

### Fixed - abandoned streamable-http session leak (#279, ADR-0049)

Abandoned streamable-http MCP sessions accumulated until server restart because FastMCP 2.x does
not forward a `session_idle_timeout` to its `StreamableHTTPSessionManager`. Fixed via an Option B
`http_app` bypass: `main()` no longer calls `mcp.http_app()` and instead builds the Starlette app
through a new module-level `_build_streamable_http_app()` helper (the SSOT shared with the smoke
test). The helper forwards `session_idle_timeout` plus `json_response` / `stateless_http` / `debug`
read off `mcp._deprecated_settings` for parity with the upstream constructor (stateless mode passes
`None` for idle). The PIN TTL (ADR-0029, 24h write-anchored) is unrelated and unchanged. No tool
change, no migration. Tool count stays **25**. Revert trigger: FastMCP forwards the kwarg natively.

#### Environment variables added

- `SESSION_IDLE_TIMEOUT` (default `3600`) - transport-layer idle TTL (seconds) for streamable-http
  sessions; non-finite or `<= 0` falls back to the default (a guard logs a warning); ignored under
  `--transport stdio`. See `docs/operations/timeouts.md`.

### Changed - concurrency-pool internals consolidated (#279, no behavior change)

The three lazily-built per-pool semaphore factories (embed / ORM / non-ORM) were unified behind a
single `_LazyBoundedSemaphore` class, and the two bounded-offload decorators (`offload_bounded` /
`offload_bounded_nonorm`) behind a single `_make_bounded_offload(pool, ...)` factory. Public wrapper
names (`_get_embed_semaphore` / `_get_orm_semaphore` / `_get_nonorm_semaphore`, `offload_bounded`,
`offload_bounded_nonorm`) are preserved. Pure refactor - all three pools keep the thread-held
`threading.BoundedSemaphore` cancel-safe semantics. No behavior change, no migration.

#### Environment variables added (PR #278 #276 G6)

- `NONORM_READ_MAX_CONCURRENCY` (default `8`) - semaphore cap for non-ORM heavy reads
  (`impact_analysis` fan-out), a SEPARATE pool from `ORM_QUERY_MAX_CONCURRENCY` (in `src/constants.py`).
- `NONORM_SLOT_ACQUIRE_TIMEOUT` (default `5`) - fast-reject timeout for a non-ORM read slot
  (in `src/constants.py`).

---

### Fixed — docs/site MCP tool-count drift (24 -> 25)

Follow-up to PR #266 (`profile_inspect`, tool 25): several current-state references still advertised "24 tools". Corrected to 25 across live-facing surfaces; immutable history (per-PR CHANGELOG/ADR-at-time notes, completed TASKS items) left untouched.

- **Real bug — `site/src/lib/tools-data.ts` was missing the 25th entry (`profile_inspect`).** `TOOL_COUNT=25` in `constants.ts` but the `TOOLS` array had only 24 rows, so the vitest drift-guard (`tools-data.test.ts`: `TOOLS.length === TOOL_COUNT`, sequential `01..TOOL_COUNT`) was red and the homepage + `/tools` grid (both data-driven from `TOOLS`) rendered only 24 cards. Added `profile_inspect` (group `superset`, num `25`); bumped `TOOL_GROUP_LABELS.superset` `(3)` -> `(4)`.
- **Site strings:** `plugins-data.ts` install highlights ("24 tools" -> "25 tools"); stale `tools-data.ts` / `tools.astro` / `tools-data.test.ts` comments.
- **Docs (current-state only):** `README.md` (active-work + Admin Settings summaries), `TASKS.md` pre-launch sign-off rows, `docs/deploy/pre-launch-checklist.md` (§6 header + tool-count history chain now ends at 25), `docs/deploy/runbooks/README.md`, `docs/adr/0046` `/ready` surface note. The `prod-smoke` runbook gained a `profile_inspect` (#25) smoke phase + sign-off row.
- **Test:** `tests/test_health_liveness_readiness.py` `_get_mcp_tool_count` mock 24 -> 25 (arbitrary liveness test data realigned to the live surface; the one value-asserting test now expects 25).

Tool count is **25** (unchanged surface — this only corrects stale advertising). No migration. Web/docs/test only.

### Added/Fixed — Batch #258-#265 + #254: output hygiene, profile introspection, EE-confusion, lexical fallback, security (PR #266)

Nine issues fixed in one batch PR. Tool count **24 -> 25** (`profile_inspect` added). No migration.

- **#260 + #259-chain — `profile_inspect` (tool 25, ADR-0028):** new `profile_inspect(name, method, odoo_version)` discriminator superset. `method='summary'` surfaces ancestor chain + direct children + deduped repos + inheritance-inclusive module count. `method='repos'` lists distinct repos across the full ancestor chain (deduped on `(url, branch)`). `method='modules'` returns a paginated module list (cap 50, `start_index` cursor) scoped to the profile with optional `repo=` filter. RBAC: ADR-0034 tenant choke preserved; `_effective_allowed` pre-check denies non-visible profiles. `get_children_profiles()` helper added to `src/db/repo_registry.py`. ADR-0028 amended.
- **#262-B — `model_inspect(method='extenders')` (ADR-0028):** adds a paginated "Extended by" list (cap 20, `start_index` cursor) to `model_inspect`. `method='summary'` truncated list and paginated total now share the same `NOT is_definition` predicate (no off-by-one). Single-page response discloses total ("Showing all N of N"). ADR-0028 amended.
- **#261 + #265-Obs4 — uniform raw-text serialization (ADR-0023):** `describe_module` was the last tool wired to dual-channel output (`output_schema=DescribeModuleOutput.model_json_schema()`). FastMCP validates `output_schema` before the not-found path returns, causing `Output validation error` for missing modules (#261). Fix: removed `DescribeModuleOutput` DTO, `_describe_module_structured` helper, and the `output_schema=` kwarg. All tools now emit plain-text tree only (`"output_schema": None`). ADR-0023 amended (§A).
  - **⚠️ BREAKING CHANGE (external MCP clients only) — `structuredContent` is now `null` for `-> str` tools.** Setting `"output_schema": None` in `READONLY_TOOL_KWARGS` suppresses FastMCP's auto-wrap, so every text-returning tool now emits `structuredContent: null` in its MCP response instead of the previous auto-wrapped `{"result": "<tree text>"}`. **Migration:** read the tool output from `content[0].text` (the canonical channel — always present), NOT from `structuredContent["result"]` (now `null`). **Impact is limited to external integrators** that parsed `structuredContent["result"]`: all in-repo consumers, Claude Code, and the skill agents already read `content[0].text`, so they are unaffected. The dedicated structured-output tools (`model_inspect` / `module_inspect` / `entity_lookup` discriminator field) are unchanged — they return `ToolResult` directly and never went through the auto-wrap.
- **#265-Obs3 — operator hints purged from agent output (ADR-0023):** shell/CLI command strings (`index-repo`, `python -m`) removed from all `-> str` MCP tool outputs (`find_override_point` null-signature branch, `session.py` ValueError, `inspect.py` no-modules branch, `server.py` list_available_versions hint). Replaced with agent-actionable references to other MCP tools (`list_available_versions()`, `list_available_profiles()`). Regression test parametrized over all three MCP files.
- **#262-A — `model_inspect` limit documented and enforced:** cap corrected (was undocumented as 200 in ADR text while code enforced 50). All caps now documented in docstrings and enforced server-side with `effective_limit = min(limit, cap)`.
- **#258 + #259-B — docstring correctness for `odoo_version='auto'` and profile inheritance:** `set_active_version`/`set_active_profile` docstrings now match runtime: `'auto'` is a valid sentinel that resolves to the session-pinned version. `profile_name` filter semantics clarified: "inheritance-resolved" (a module visible via ancestor profile IS visible to its descendants).
- **#263 — EE-confusion: OPL-1 Viindoo modules no longer mislabeled as Odoo Enterprise (ADR-0036):** `_edition_label` now checks `_FIRST_PARTY_EDITIONS = {"viindoo"}` before the license lookup, so `edition='viindoo'` yields a Viindoo label regardless of license field. EE-confusion warning (`_is_ee_by_edition`) gates only on `edition='enterprise'` (OEEL-1 modules), not on OPL-1. OPL-1 is the Odoo Proprietary License for third-party apps; it is NOT Odoo Enterprise. ADR-0036 amended.
- **#264 — `find_examples` lexical fallback when embedder is down (ADR-0047):** new `src/mcp/example_lexical.py` helper provides an entity-name-first ILIKE search across the embeddings table without hitting the embedder. When embedding fails, `find_examples` returns degraded-but-useful lexical results labeled `match: lexical`, or a structured zero-result banner, instead of `RuntimeError`. Tenant choke (ADR-0034) preserved in the fallback SQL. ADR-0047 amended.
- **#254 — `TestOsmReaderGrant*` tests skip when DB user lacks CREATEROLE:** `tests/conftest.py` helper `_ensure_osm_reader` now catches `psycopg2.errors.InsufficientPrivilege` and issues `pytest.skip(...)` with a clear reason, instead of erroring. 8 grant-related cases skip cleanly on unprivileged CI runners; they run and pass on PG16 with CREATEROLE. New unit-tier test (`tests/test_conftest_osm_reader_helper.py`) verifies both branches without a real DB.
- **Security (M6 / CWE-209) — exception-detail leak suppressed across all tools:** `{type(e).__name__}: {e}` interpolation removed from all agent-facing `-> str` handlers (`suggest_pattern`, `set_active_version`, `set_active_profile`, `list_available_profiles`, `find_style_override`, `resources.py` stylesheet handler). Full exception detail is now logged server-side (`logger.warning(..., exc_info=True)`); agents receive a generic actionable message. ADR-0023 amended (§B).
- **Ops — `ops/backfill_module_profile.cypher` STEP 2/3 made executable:** VERIFY and drill-down Cypher statements are now proper `;`-terminated executable statements (were comment fragments). Running the file end-to-end via `cypher-shell` now includes verification. `docs/deploy.md §3.6c` documents mandatory deploy ordering: writer deploy -> backfill -> off-peak `--full` reindex.
- **Dead code removed:** `DescribeModuleOutput` DTO (`dto.py`), `_describe_module_structured` helper, dead `_ensure_osm_reader` local defs in three migration test files (replaced by conftest helper).

**Deploy note (for existing indexed instances):** run `ops/backfill_module_profile.cypher` via `cypher-shell` after deploying the writer fix, then schedule an off-peak `--full` reindex per `docs/deploy.md §3.6c`. No Postgres migration required.

### Fixed — literal CSS selector / SCSS variable lookup returned 0 (#255, ADR-0047)

- **Root cause (HNSW post-filter recall collapse):** `find_style_override(".o_list_view")`
  and `find_examples(".o_list_view", chunk_types=["css","scss","less"])` returned **0**
  while a natural-language query with the same filter returned 3, with a healthy embedder.
  Both tools ran pure pgvector ANN over the HNSW index with `chunk_type` as a post-filter and
  no cosine threshold; the `INSTRUCT_NL_TO_CODE`-wrapped literal selector became an
  out-of-distribution vector, so 0 of the top-`ef_search` candidates survived the post-filter.
- **Fix — literal-first lookup:** a verbatim CSS token (selector / `$`/`@` variable / mixin) now
  runs a deterministic substring ILIKE **before** ANN, via the shared `_literal_style_lookup`
  helper. The column is routed by token shape (selectors → `entity_name`; variables → `content`,
  the only place the variable name lives). ANN backfills remaining slots; results merge + dedup on
  `(chunk_type, module, file_path, entity_name, chunk_idx)` with literal ranked above semantic
  (deterministic `LITERAL_RANK_FLOOR + (n-i)*eps` tiebreak in the `find_examples` rerank). The NL
  ANN path is unchanged (zero regression).
- **New pure helper `src/mcp/style_literal.py`** (`is_literal_token` / `literal_column` /
  `ilike_pattern`): selector-shape detection (`.`/`#`/`[`/`&`/combinator/compound + bare BEM idents),
  at-rule-keyword flood guard (`@media`/`@import`/… → not literal; LESS `@brand-primary` → literal),
  and LIKE-metacharacter escaping with `ESCAPE '\'`.
- **General HNSW mitigation (flag-gated):** `_set_iterative_scan` issues
  `SET LOCAL hnsw.iterative_scan='relaxed_order'` (pgvector ≥0.8) before each ANN execute, inside the
  existing `_rls_read_tx` transaction, gated by the new `HNSW_ITERATIVE_SCAN` constant (set `''` to
  revert). Accepted trade-off: minor non-exact ordering of filtered-semantic results.
- **Embedder-outage robustness:** a literal style query never fetches/embeds on the hot path, so
  literal lookups still serve when the embedder is down — fixed symmetrically in both sync bodies
  and both async wrappers (`find_style_override`, `find_examples`).
- **Docstring fix:** the fabricated `find_style_override` example (`css · selector:.o_list_view`,
  `score 0.87`, `Found 2`) is replaced with realistic output (css `entity_name` is raw, scss/less
  has the `selector:` prefix; `$o-brand-primary` resolves via its declaration in `content`).
- **Scope:** both `find_style_override` and `find_examples` (only when `chunk_types ⊆
  {css,scss,less}` and the query is literal-shaped). `pg_trgm` GIN index deferred (current rowset
  makes ILIKE sub-millisecond). **Tool count stays 24; no migration.** Tenant choke
  `profile_name = ANY(%s)` (ADR-0034) preserved. See [ADR-0047](docs/adr/0047-literal-first-style-lookup.md).
- **Out of scope (tracked separately):** the intermittent embedder timeout is GPU VRAM contention
  (one RTX 3050 8GB shared by the embedding model + the coder model) — an ops fix, not a code fix.

### Added — reveal auto-minted default API key once after signup (PR #256)

- **Onboarding key visibility (UX gap):** new password (verify-email) and OAuth signups
  auto-mint a free-plan API key, but the plaintext was discarded at the mint call sites
  (`signup.py`, `oauth.py` — the `_mint_default_api_key` return value was thrown away) so users
  never saw it and had to manually create a second key. `POST /api/auth/verify-email` and
  `POST /api/auth/oauth-login` now return the minted plaintext as `new_api_key` (`null` for
  returning users, already-keyed users, or mint failure — fail-closed, never a 500). It is carried
  to `/account/api-keys` and revealed once in the existing copy-once banner:
  - password flow → `sessionStorage['osm-new-api-key']` (forwarded SSR→client via `define:vars`);
  - OAuth server-side 302 → a short-lived JS-readable cookie `osm_new_key`
    (`Path=/account/api-keys`, `Max-Age=60`, **`SameSite=Lax` — NOT Strict**: Strict is dropped on
    the OAuth redirect hop, mirroring the session-cookie rationale in `app.py`). `buildOAuthCallbackResponse`
    switched to `Headers.append` so the session cookie is never overwritten.
  - New non-admin OAuth signups are routed to `/account/api-keys` (overriding a deep-link `?return=`)
    so the one-time key is never stranded; the reveal consumes both carriers once and only displays
    `osm_`-prefixed values.
- **By design / unchanged:** lazy-mint `GET /api/api-keys` stays metadata-only (an idempotent GET
  must not surface a one-time secret); plaintext is never persisted server-side. Web/Astro only —
  **tool count stays 24; no migration.**

### Fixed/Added - #251 per-session MCP pin keying + profile read path wired

- **#251 (correctness, concurrency):** the sticky session pin (ADR-0029) was keyed by
  `api_key_id` **alone**, so concurrent Claude Code sessions on one API key clobbered each
  other - `set_active_version`/`set_active_profile` (and any resolving `odoo_version='auto'` or
  `profile_name`-omitting call) raced last-write-wins across sessions. Fix: key the pin by the
  composite `(api_key_id, mcp_session_id)` (the `mcp-session-id` header is read at tool-body
  time, reliable since #248/#250), so each live MCP session gets its own pin; stdio / CLI /
  header-less callers fall back to the `_nosession` sentinel bucket (pre-#251 single-pin-per-key
  semantics). **Storage moves to in-memory** as the source of truth (bounded by
  `MCP_SESSION_PIN_MAX`, default 50000, oldest-by-`set_at` evict; 24h in-memory idle TTL); the
  `api_key_session_state` Postgres table is now **vestigial - no longer read or written, but kept
  (not dropped)**. Pins **reset on server restart** (the `mcp-session-id` is ephemeral) - clients
  re-run `set_active_*` or pass explicit versions.
- **#251 (profile read path wired, narrowing-only):** the previously-dead profile read path is
  now live - `resolve_profile_v2`'s pinned profile is injected at the top of `_scope` (Neo4j) and
  `_effective_allowed` (pgvector) when a tool omits `profile_name`, then **re-validated at read
  time** through the existing ADR-0034 tenant choke. Strictly narrowing-only: the pin can only
  shrink the visible set within `own ∪ shared`, an out-of-scope pin on a scoped tenant fail-closes
  to deny-all, and admin stays unrestricted. **No new per-key `allowed_profile_ids` authz column**
  - the larger profile-authz design stays deferred; this only un-defers reading the
  already-recorded convenience default through the already-existing gate. No migration; no client
  code change required; tool count stays **24**. ADR-0029 amended.

### Fixed — #248 session version/profile pin ignored over HTTP + #237 owner-facing job errors

- **#248 (correctness, prod bug):** over the stateful streamable-HTTP transport,
  `set_active_version('16.0')` returned success but a later `model_inspect(..., odoo_version='auto')`
  silently resolved to the **latest** indexed version (e.g. 19.0) — the sticky-session contract
  (ADR-0029) was a no-op. Root cause: `AuthMiddleware`'s `request.state.api_key_id` did not survive
  the BaseHTTPMiddleware↔session-manager↔`request_ctx` boundary, so the tool body read the
  `'default'` sentinel and the session DB write/read no-op'd. Fix: recover the numeric PK from the
  always-surviving `X-API-Key` header via the warm auth cache in
  `UsageLogMiddleware.on_call_tool`/`on_read_resource` (`_recover_identity_from_header`) — one
  source-repair that fixes the version pin, profile pin, `odoo://auto/...` resources, and the
  usage/audit/tenant-attribution call sites that were also mis-attributed to `'default'`.
  `set_active_version`/`set_active_profile` now emit **honest receipts**: success only when the row
  was persisted; a loud error on a skipped write over authenticated HTTP; a gentle no-op note on
  stdio/CLI (silent `.debug` skip → `.warning`). The `set_active_version` success receipt also drops
  the obsolete "calls that omit `odoo_version=` will resolve to this version" wording (omission is
  now a validation error after the ADR-0029 required-version amendment) — it teaches "pass
  `odoo_version='auto'` to reuse this pin" instead (closes the surface-description point raised on
  Viindoo/odoo-mcp-client#38). New tests `tests/test_mcp_session_header_fallback.py` (RED-able
  real-hook regression) + `tests/test_mcp_session_receipt_honesty.py`. No migration; tool count stays
  **24**. ADR-0029 amended.
  > **Note (pinned-stack non-repro):** the state-loss was confirmed live on production but does NOT
  > reproduce under the currently pinned mcp 1.27.0 / fastmcp 2.14.7 / starlette 1.0.0 stack locally
  > (`request.state.api_key_id` survives there). The header-fallback is therefore a robust
  > defense-in-depth recovery that activates exactly on the prod topology that loses state, and is a
  > no-op where state already propagates — so it is safe to ship regardless of stack.
- **#237 follow-up (web-UI UX, non-security):** `GET /api/jobs/{id}/status` now returns a **sanitized
  category summary** of `error_msg` to a non-admin job owner (in-scope) instead of `null`, so the
  self-service portal can show *why* an index failed without leaking server paths / repo URLs / stack
  traces. Fixed-category mapping (`sanitize_job_error`) never echoes raw text — unrecognised errors
  fall to a generic default, so it is exhaustive-by-construction against current and future error
  producers. Admin still receives the full raw `error_msg`; `pid` stays admin-only; out-of-scope
  still 404. J2/J9 updated to the new contract + new J10 (category mapping + raw-path/URL stripped +
  admin-sees-raw). No migration.

### Fixed/Added — Issues #236/#237/#238 + require explicit odoo_version (PR #241)

- **#238 (correctness):** `model_inspect(method='fields')` now flags `related=` and `readonly`
  on fields (and `required` in the list view). Stored-related fields are no longer misread as
  writable. New `:Field` properties `readonly`/`inverse`/`effective_readonly`
  (`src/indexer/writer_neo4j.py`, `parser_python.py`, `models.py`); detail view gains a
  `Readonly:` line. Pre-reindex nodes degrade gracefully (markers omitted, never a misleading
  `Readonly: No`).
- **#237 (security, IDOR):** `GET /api/jobs/{id}/status` is now tenant-scoped (resolve
  `profile_name → profiles.tenant_id`, `is_in_scope`, unified `404` no-oracle, `error_msg`/`pid`
  redacted for non-admin). Same-class sweep: `clone-status`, `core-symbol-counts`, admin-gate on
  `backup status/stream`, auth on `ssh-keys-list`. Regression guard test enforces scope review on
  new sensitive GET routes. No migration (`profiles.tenant_id` from m13_002).
- **#236 (dev/CI):** restore-upload 403 fixed — root cause was a `127.0.0.1` vs `localhost`
  Origin mismatch (Astro `allowedDomains` empty). `ASTRO_DEV_ORIGIN`→`allowedDomains` at build
  time; `checkOrigin` stays `true` (prod posture unchanged). `parseDevOrigin` extracted to a
  shared SSOT module. ADR-0019 amended.
- **Require explicit `odoo_version` (ADR-0029 amend):** 19 version-bearing MCP tools now make
  `odoo_version` a **required** parameter (omission → validation error), so a long-running LLM
  session can no longer silently fall back to the latest-indexed version. Session/bootstrap tools
  (`set_active_version`, `set_active_profile`, `list_available_*`) and `odoo://` resources keep
  sentinel behaviour. Mirrored in the `odoo-mcp-client` tool surface (Viindoo/odoo-mcp-client#35 —
  **merge in sync**). Tool count stays **24**.

> **⚠️ Deploy — Neo4j metadata backfill required (do NOT blindly run `--full`):**
> #238 adds `:Field` graph properties but does **not** change pgvector embeddings. To populate
> them on an already-indexed production DB, run a **Neo4j-only backfill that skips re-embed**:
> `python -m src.indexer index-repo --all --full --no-embed`. `--full` is an in-place `MERGE`
> upsert (NOT a wipe); incremental is **insufficient** (unchanged `head_sha` → skip). Running
> `--full` *without* `--no-embed` would needlessly re-embed all of pgvector (~a full day).
> **Operators MUST investigate production state first** (diff scope, embedding model/dim, running
> jobs, time estimate, backup) per
> [`docs/deploy/runbooks/graph-metadata-backfill.md`](docs/deploy/runbooks/graph-metadata-backfill.md).

### Added — Analytics app_setting + /api/site-config extension (PR #225)

- **`analytics.ga_measurement_id` setting** — new Tier-1 runtime setting (category `analytics`,
  default `""`) in `SETTINGS_CATALOGUE` (`src/settings_registry.py`). 29th catalogue entry
  (18th non-billing Tier-1 setting). Readable without auth for the site config endpoint.
- **`GET /api/site-config` extended to 5 fields** — now includes `ga_measurement_id` alongside
  the existing `paid_checkout_enabled`, `helpdesk_url`, `site_version`, and `signup_enabled`.
  The Astro `<Analytics>` island reads this field at SSR time to inject the GA snippet only
  when a measurement ID is configured (no hardcoded GA ID in source).
- Tool count stays **24** (web/settings layer only; no new MCP tools; no migration).

### Added — HTTP readiness probe /ready (PR #229)

- **`GET /ready`** — new HTTP readiness endpoint on the MCP port (`:8002`). Returns `200 OK`
  with `{"status": "ready", "embeddings_total": N, "embeddings_by_chunk_type": {...}}` when
  the server is ready to serve (Postgres reachable + at least one embedding row present).
  Response is cached for 60 seconds (avoids per-request `SELECT COUNT(*)` on a large table).
  Returns `503 Service Unavailable` when not ready (e.g. DB unreachable at startup).
  **`/ready` is NOT an MCP tool** — it is an HTTP-only probe; tool count stays **24**.
- **Distinction from `/health`:** `/health` is a pure liveness probe (no DB I/O, returns
  `{"status": "alive", "version": "..."}` immediately). `/ready` is the readiness probe
  that confirms the data plane is populated and operational. ADR-0046 §observability contract.
- **`embeddings_total` / `embeddings_by_chunk_type`** are now served from `/ready` (not
  `/health`). `/health` returns `null` for these fields until the first `/ready` hit (per
  ADR-0010 amendment in ADR-0046).
- nginx template (`docs/deploy/nginx-m8.conf`) updated to include the `location = /ready`
  block alongside the existing `/health` location. (R6 code-review wave.)

### Added / Changed — Developer-first landing redesign + /examples showcase (feat/landing-living-cartography, PR #232)

Tool count stays **24** (web/Astro layer only; no new MCP tools; no migration).

- **New `/examples` page + `ExamplesShowcase` island.** 5 before/after scenarios
  (`model_inspect`, `find_override_point`, `impact_analysis`, `find_deprecated_usage`,
  `check_module_exists`) — ungrounded hallucination vs graph-verified output + token cost.
  `examples-data.ts` is the SSOT (English-only, mirrors the MCP tool surface); FAQ JSON-LD
  + a static, deep-linkable scenario grid for SEO/no-JS. The landing `PromptSimulator`
  now sources the first 3 scenarios from the same SSOT (no duplicate data).
- **Developer-first repositioning.** Section 01 "Built for everyone shipping Odoo." →
  "The Odoo intelligence layer your AI was missing." (kicker "BUILT FOR DEVELOPERS").
  Hero adds a "hallucination tax" callout (`account.invoice.search` vs `account.move`,
  `customer_id` vs `partner_id`). `PersonaCards` re-tiered: Developer full-width spotlight
  (primary), Consultant + CEO/PM secondary, BA/Sales + Marketer compact referral path.
- **Art direction "Living Cartography" (dark-luxury).** Glass surfaces, aurora field,
  grain texture, gradient text, scroll-reveal in `global.css`; `tailwind.config.mjs` adds
  glow/lift shadows + motion keyframes. Honours `prefers-reduced-motion` + `<noscript>`.
- **Nav:** "Live demo" → "Examples"; all "See examples" links now route to `/examples`.
- **A11y / hygiene:** hero callout uses dark-surface red (WCAG AA on glass); deep-link
  `#hash` targets reveal immediately; removed orphaned `.btn-*` CSS; added a `/examples`
  browser smoke test.

### Fixed — m13_018 backfill O(n²) → O(n) keyset-by-PK (issue #230)

- **`migrations/m13_018_embedding_model_dim.sql` backfill was O(n²) (LOW–MED, ops/tech-debt):**
  the loop used `WHERE ctid IN (SELECT ctid FROM embeddings WHERE embedding_model IS NULL LIMIT 10000)`.
  The `IS NULL` predicate has no supporting index, so every batch was a full sequential scan past an
  ever-growing filled prefix → `O(n²/batch_size)` (32+ min on prod's 591k-row / 7.3 GB table). Fixed by
  range-batching over the `BIGSERIAL` primary key (`id >= lo AND id < lo + step`, step 10k) so each batch
  is a bounded PK index-range scan → `O(n)`. Per-batch `COMMIT` retained (bounds lock + WAL, independent
  of scan cost); `step` kept small so each COMMIT caps WAL/lock at ≤ step wide-vector rows. Backfill
  stays idempotent (`AND embedding_model IS NULL`).
- **No re-deploy needed:** prod m13_018 already applied and finished with the old loop; yoyo tracks by
  migration id (not file content), so editing the file does not re-run it on migrated instances. This is
  a forward-looking fix for fresh-install / restore / CI / copy-paste reuse.
- **Regression guard:** `tests/test_m13_018_embedding_model_dim.py::test_backfill_is_bounded_not_repeated_seqscan`
  asserts the backfill range-batches over the PK and that the O(n²) `SELECT ctid … IS NULL … LIMIT`
  signature does not reappear. Perf-note added to `docs/huong-dan-stack.md` (§8) as the reusable pattern.
- Tool count stays **24**; no schema/migration-number change.

### Fixed — Code-review wave (R6): diagnostics alive-status + runbook/nginx /ready alignment

- **`src/diagnostics.py` mcp_health check false-error (HIGH):** `/api/diagnose` was permanently
  reporting `mcp_health=error` even when the server was healthy. Root cause: check compared
  `health_status == "ok"` but `/health` now returns `status: "alive"` (pure liveness, ADR-0046
  PR #227). Fixed: accept both `"alive"` (new) and `"ok"` (legacy) so diagnostics is correct
  across deployed versions. Detail message updated to clarify liveness context.
- **`docs/deploy/runbooks/post-pr-ops.md`:** Precondition health check updated from
  `expect "healthy"` → `expect "alive"` (liveness); added a second command showing `/ready`
  for readiness + embeddings counts.
- **`docs/deploy/reindex-v8-v19-runbook.md`:** GAP1 verify command switched from
  `/health` to `/ready` (`embeddings_total` is `null` on `/health` until the first `/ready`
  hit; `/ready` runs the real `SELECT COUNT(*)`).
- **`docs/deploy/nginx.conf.example`:** Added `/ready` location block (readiness probe) alongside
  the existing `/health` (liveness); clarified comments distinguishing the two endpoints.

---

### Fixed / Added / Changed — Token-bounded embedding, provider abstraction, MCP anti-hang (#226 #227)

Tool count stays **24** (no new MCP tools; `/ready` is a new HTTP endpoint, not a tool).
**Migration required on deploy:** `m13_018_embedding_model_dim.sql` (after m13_017).

#### Fixed — #226: token-bounded chunking (ADR-0044)

- **Root cause:** the chunking layer (`_sliding`, `make_pattern_chunks`, view/JS/style chunk helpers)
  split text by character window only. Character count is not a reliable proxy for token count;
  large patterns and code-dense chunks could exceed the embedder model's context window
  (`EMBEDDER_NUM_CTX`, default 4096 tokens), producing truncated or erroneous vectors.
- **Token helpers (`estimate_tokens` / `split_by_token_budget`)** added to `src/indexer/embedder.py`
  (module-level, shared with the chunking layer). Cheap heuristic: `ceil(len(text) / chars_per_token)`.
  Deliberately conservative (low ratio = over-estimate = safe over-split direction).
- **`_sliding` token-aware:** after each char window is produced, `_token_split_window` further
  splits by `EMBEDDER_TOKEN_BUDGET` (default 3500 tokens) if needed. Same pattern applied in
  `make_pattern_chunks`, `make_view_chunks`, `make_js_chunks`, `make_style_chunks`.
- **MCP query cap (`_cap_query_text`):** user-supplied query/intent/selector strings capped to
  `EMBEDDER_TOKEN_BUDGET` tokens before embedding. Only the leading chunk is used for search.
- **Truncation choke-point (`_truncate_to_ctx`):** last-resort safety-net in `_BaseHttpEmbedder`
  clamps any text exceeding `num_ctx * chars_per_token` chars with a `WARNING` log. Never splits
  into extra vectors; `len(out) == len(texts)` invariant preserved.
- **Bug B — length guard in `_embed_one`:** if the backend returns a different number of vectors
  than input texts, `RuntimeError` is raised immediately (prevents silent chunk-to-vector misalignment
  in the `embeddings` table).
- **Resilient skip-log (`_embed_chunks_resilient`):** `write_module_embeddings` now uses this helper.
  Happy path: one batch embed call. On batch failure: degrade to per-chunk embedding; any chunk that
  fails individually is logged as `WARNING` and skipped. A single malformed chunk cannot abort the
  entire module write.

New env vars: `EMBEDDER_NUM_CTX` (default `4096`), `EMBEDDER_TOKEN_BUDGET` (default `3500`),
`EMBEDDER_CHARS_PER_TOKEN` (default `3.0`). See [ADR-0044](docs/adr/0044-token-bounded-embedding.md).

#### Added — Provider abstraction (ADR-0045)

- **`EmbedderClient` structural Protocol** — `model`, `dim`, `num_ctx`, `chars_per_token` read-only
  attrs + `embed()` / `embed_async()` methods. `@runtime_checkable` so tests can assert the contract.
- **`_BaseHttpEmbedder`** — shared batch / retry / timeout / observability machinery. Subclasses
  override only: `endpoint_path`, `query_instruction`, `_build_payload`, `_extract_vectors`.
- **`OpenAICompatEmbedder`** — new `/v1/embeddings` client (POST `{model, input}`, extract
  `data["data"][i]["embedding"]`). No INSTRUCT prefix (symmetric models). Covers OpenAI, Voyage AI,
  TEI, vLLM, LiteLLM.
- **`make_embedder(backend, **kwargs)` factory** — selects `Qwen3Embedder` (`ollama` / `qwen` /
  `qwen3`), `OpenAICompatEmbedder` (`openai` / `tei` / `voyage` / `vllm` / `litellm`), or
  `FakeEmbedder` (`fake` / `test`) based on `EMBEDDER_BACKEND` env var (default `ollama`).
- **`embedding_model` + `embedding_dim` columns** — migration `m13_018` adds two columns to the
  `embeddings` table; existing rows backfilled to `('qwen3-embedding-q5km', 1024)`. Writer stamps
  every new row with the live embedder's `model` and `dim` attributes. `ON CONFLICT DO UPDATE` also
  refreshes provenance on re-index.
- **Fail-fast dim mismatch guard (`src/db/embedding_guard.py`)** — `assert_dim_matches(conn, dim)`
  raises `EmbedderDimMismatch` if the configured dim differs from the stored dim. Called once per
  `write_module_embeddings` batch. Prevents silent cosine-similarity corruption across incompatible
  vector spaces. **Switching embedding dimension requires a full reindex.**
- `EMBEDDER_BACKEND` env var added (default `ollama`). See [ADR-0045](docs/adr/0045-embedding-provider-abstraction.md).

#### Fixed — #227: MCP embed concurrency + anti-hang (ADR-0046)

- **Root cause (production wedge ~11h):** FastMCP invokes `sync def` tool handlers directly on the
  asyncio event loop thread. The three query-embed tools called `embedder.embed()` (blocking HTTP via
  `httpx.Client`) synchronously, freezing the entire event loop — including `/health`. Evidence: TCP
  `Recv-Q` grew 113→147 during wedge; wedge duration ~11h exceeded the 1200s batch timeout by ~30x.
- **Async hot path:** `find_examples`, `suggest_pattern`, `find_style_override` converted to
  `async def` and embed via `embedder.embed_async()` (runs `embed()` in a worker thread via
  `asyncio.to_thread`). Event loop stays free during embed.
- **Short query timeout (30s):** `embed_async(read_timeout="query")` uses `TIMEOUT_EMBEDDER_READ_QUERY`
  (default 30s), separate from the 1200s batch timeout. A single hung query embed fails fast rather
  than blocking a user for 20 minutes.
- **`asyncio.Semaphore` cap (`EMBEDDER_MAX_CONCURRENCY`, default 4):** bounds concurrent in-flight
  embed requests. Semaphore constructed lazily on first use (must be inside the running event loop).
- **Fast rejection (`EmbedOverloaded`):** callers wait at most `EMBEDDER_SLOT_ACQUIRE_TIMEOUT`
  (default 5s) for a slot. On timeout: raise `EmbedOverloaded` — surfaced as an actionable overload
  message instead of an unbounded queue.
- **uvicorn `limit_concurrency`:** set to `EMBEDDER_MAX_CONCURRENCY * 16` at server startup. Beyond
  this ceiling, uvicorn returns HTTP 503 immediately (not queuing). Tunable via `MCP_LIMIT_CONCURRENCY`.
- **`/health` — pure liveness, no DB I/O:** removed all `SELECT COUNT(*)` and pool checkout from the
  liveness path. `/health` reads a module-level cache (populated by `/ready` hits) in O(1), pool-
  independent. The `embeddings_total` / `embeddings_by_chunk_type` fields are retained in the
  response body (backward compat) but are `null` until the first `/ready` hit.
- **`/ready` — readiness probe with 60s cache:** new HTTP endpoint (`GET /ready`) runs Neo4j +
  Postgres connectivity checks + the `SELECT COUNT(*)` scan. Results cached 60s in-memory
  (double-checked lock); a burst of readiness probes triggers at most one DB scan per TTL. Not an
  MCP tool; **tool count stays 24**.

New env vars: `EMBEDDER_MAX_CONCURRENCY` (default `4`), `EMBEDDER_TIMEOUT_READ_QUERY` (default `30`),
`EMBEDDER_SLOT_ACQUIRE_TIMEOUT` (default `5`), `MCP_LIMIT_CONCURRENCY` (default `EMBEDDER_MAX_CONCURRENCY * 16`).
See [ADR-0046](docs/adr/0046-mcp-embed-concurrency-anti-hang.md).

---

### Fixed / Added — Public data-driven site-config, waitlist fix, standalone benchmark, GA4 (feat/website-data-driven-launch)

Tool count stays **24** (web/Astro/settings layer only; no new MCP tools).
**No migration** — the one new setting is seeded by the idempotent settings bootstrap (`ON CONFLICT DO NOTHING`).

- **Fixed: Waitlist never hid on `/pricing` even with billing enabled (root-cause = wrong data source).** `pricing.astro` read `billing.paid_checkout_enabled` + `billing.polar_checkout_url_map` from `GET /api/admin/settings` — an **admin-only** endpoint. A logged-out visitor's request returned 401/403, so `paidCheckoutEnabled` stayed `false` forever and every paid plan fell back to "Join Waitlist". Flipping the flag could never reach the public. Now the page reads checkout state from the **public** `GET /api/site-config` (single fetch). Per-plan fallback preserved (plan with a checkout URL → "Subscribe"; plan without → "Join Waitlist"); the bottom waitlist form renders only when ≥1 paid plan still lacks a checkout URL.
- **`GET /api/site-config` is now the single public runtime-config point.** Extended response contract (still no-auth, reuses the 3-tier settings resolver with its 60s L1 LRU — no new cache): `{ helpdesk_url, site_version, paid_checkout_enabled: bool, checkout_url_map: {slug:url}, ga_measurement_id: str }`. Polar checkout URLs are public buy-links, safe to expose.
- **`analytics.ga_measurement_id` setting (29th catalogue entry, new `analytics` category).** Default `""` (analytics off until an admin sets a `G-XXXXXXXX` id). Admin-tunable, data-driven — no rebuild to change/disable.
- **GA4 with Consent Mode v2 cookie banner, fully runtime/data-driven.** `GoogleAnalytics.astro` resolves the measurement id **client-side** from `/api/site-config` at page load (NOT baked at build) so it works identically on prerendered pages (landing, `/benchmark`) and SSR pages, and needs no rebuild. Consent defaults to denied for all storage; `CookieConsentBanner.tsx` (React island) prompts only when GA is configured and writes `osm_analytics_consent` to localStorage, calling `gtag('consent','update')` on accept. CSP (`site/src/middleware.ts`) gains `https://www.googletagmanager.com` (script-src) + `https://www.google-analytics.com` + `https://www.googletagmanager.com` (connect-src); `test_csp_headers.py` updated.
- **Standalone `/benchmark` showcase page + 4-axis examples.** New `site/src/pages/benchmark.astro` (prerendered) renders 7 cases across the value axes **Accuracy (no hallucination) · Full codebase picture · Token savings · Speed**. `benchmark-data.json` schema gains `title` + `accuracy`/`completeness`/`speed` fields; every `with_mcp` token count is **live-measured** against the indexed graph via the odoo-semantic MCP tools (tiktoken `cl100k_base`), `without_mcp` is a documented methodology estimate. Nav "Benchmark" now points to `/benchmark`; landing `#benchmark` becomes a teaser linking to it; `/benchmarks` remains the methodology page.
- **i18n: English-only public surface.** Translated the 3 benchmark `query` strings (were Vietnamese, shown on the landing cards) and the comments in `site/src/lib/plugins-data.ts` to English.

### Added / Changed / Fixed — Launch prep: install MCP-first, SEO/brand, legal compliance, checkout consent (feat/launch-prep)

Tool count stays **24** (web/Astro/billing layer only; no new MCP tools).
**Migration required on deploy (after m13_016):** `m13_017_withdrawal_consent.sql`.

- **Install page is MCP-first.** `/install/` (static HTML) + homepage `InstallSnippets.astro` now lead with the core client plugin `odoo-semantic-mcp` as the primary 3-step path (marketplace → install → `/odoo-semantic-mcp:connect`); `odoo-semantic-skills` is promoted afterward as an optional free (MIT) advanced add-on. `plugins-data.ts` SSOT gains a primary `installMcp` alias. `OpenSourcePlugins.astro` repositions MCP as core connector, skills as add-on.
- **Brand convention (SSOT).** New `BRAND_FULL`/`BRAND_SHORT`/`BRAND_DEF` in `site/src/lib/constants.ts`. "Odoo Semantic MCP" (full name) is primary across titles/H1/legal/first-mention/footer; "OSM" is the shorthand. Fixed wordmark (full name no longer drops "MCP" on mobile), unified logo `alt`, repaired Admin/Account/Tenant sidebar lockups, footer now prints the product name + defines "OSM (Odoo Semantic MCP)" once.
- **SEO + AI-discovery.** Canonical tags + JSON-LD (`Organization` in BaseLayout, `SoftwareApplication` on homepage, `Product`/`Offer` on pricing) + OG/Twitter on auth pages. Data-driven sitemap via `@astrojs/sitemap` (replaces drift-prone static `sitemap.xml`; now includes `/tools`, `/bootstrap`, `/terms`, `/privacy`, `/refund`; excludes auth/admin/account/tenant). New `public/llms.txt`. `robots.txt` disallows `/admin/`, `/account/`, `/tenant/`. `/benchmarks` (was orphaned) now renders shared SiteHeader/SiteFooter; homepage gains "See all tools →" / "Full methodology →" cross-links.
- **Legal pages — B2B + B2C compliant (B2B + B2C compliant; CEO sign-off 2026-06-01, external counsel pass recommended post-launch).** `terms`/`privacy`/`refund` rewritten per dual legal review + EU CRD research: submitter represent-and-warrant + indemnity + notice-and-takedown (ADR-0036 D5), derivative metadata/embedding license grant, Polar Merchant-of-Record / seller-of-record disclosure, liability-cap statutory carve-outs, EU consumer-forum clause. Refund split into B2B (all-sales-final) / EEA-UK consumers (14-day withdrawal + **pro-rata** mid-period per CRD Art. 9/14(3)/16(a) — **not** absolute no-refund) / VN+other. Full data-processor list (hosting, email, OAuth, hCaptcha, Polar as independent controller). Vietnamese-language versions for VN consumers (Law 19/2023 Art. 23). Legal entity + contact + effective-date SSOT in `contact.ts` with graceful-degradation for unfilled placeholders.
- **CRD-compliant checkout consent (billing).** New buyer-type capture (business/consumer) + non-pre-ticked withdrawal-waiver checkbox (CRD Art. 22) at checkout (`/account/billing` pre-redirect, since Polar checkout is URL-map based); consumer-without-waiver is blocked, business path skips the waiver. Persisted via `m13_017` (`subscriptions.buyer_type` + `withdrawal_waiver_accepted_at`). Durable-medium confirmation email (`src/web_ui/email.py`, CRD Art. 7(3)/8(8)). New endpoints in `src/web_ui/routes/account.py`; `_billing-island.tsx` consent modal. 10 new postgres integration tests.

- **Legal entity + contacts filled; DRAFT removed (CEO-authorized).** Real Viindoo Technology Joint Stock Company details (business reg-no 0201994665, registered address, hotline), effective date 2026-06-01, and `support@`/`sales@`/`privacy@`/`legal@viindoo.com` are now in the `contact.ts` SSOT. Public-page emails render via a new `ObfuscatedEmail.astro` component (JS-assembled; no plaintext address or `mailto:` in the static HTML — anti-harvest). DRAFT badges removed from terms/privacy/refund on CEO sign-off.

> **Launch gate (runtime ops, not in this PR):** legal text is CEO-authorized (no external counsel review yet — a post-launch counsel pass is recommended; no-refund-absolute for B2C subscriptions stays unlawful under EU CRD, which is why the compliant pro-rata mechanism ships here). Enabling live paid sales is a production runtime step, not a code change: an admin must set `billing.paid_checkout_enabled=true` and configure `billing.polar_checkout_url_map` in Admin Settings, and complete Polar KYB. Self-hosted deploys re-point `repos.local_path` / set `Astro.site` as usual.

### Added / Changed / Fixed — Pricing UX, /tools page, helpdesk setting, plugin split (feat/site-pricing-ux, PR #223)

Tool count stays **24** (web/Astro layer only; no new MCP tools).
**Migrations required on deploy (after m13_014):** `m13_015_pricing_model.sql` + `m13_016_plan_min_seats.sql`.

- **Per-seat pricing data layer.** Two new migrations:
  - `m13_015_pricing_model.sql` — adds `plans.pricing_model TEXT CHECK IN ('flat','per_seat')` (default `'flat'`); seeds `pro` + `team` plans as `per_seat`.
  - `m13_016_plan_min_seats.sql` — adds `plans.min_seats INTEGER` (display SSOT); seeds `team.min_seats = 3` to match `billing.team_min_seats` enforcement default. Note: `plans.min_seats` = display SSOT (pricing page copy); `billing.team_min_seats` setting = enforcement SSOT at checkout — keep in sync manually.
  - `GET /api/plans` now returns `pricing_model` + `team_min_seats` + `min_seats` fields. Admin plan editor gains a `pricing_model` dropdown and `min_seats` input.
- **`support.helpdesk_url` setting (28th catalogue entry).** New `support.*` category in `src/settings_registry.py`. Default `""` (helpdesk link hidden when empty).
- **`GET /api/site-config` endpoint (public, no auth).** Returns `{helpdesk_url, site_version}` — the only two fields safe for anonymous exposure. Exempt from auth middleware (`src/web_ui/middleware.py`). Consumed by `SiteHeader` to render the helpdesk link.
- **`/tools` page** (`site/src/pages/tools.astro`) — new public route listing all 24 MCP tools + 7 resources, with links to the install page.
- **Shared `SiteHeader` + `SiteFooter` components** (`site/src/components/`) — unified header/footer for public marketing pages (landing, pricing, tools); replaces duplicated inline markup.
- **Auth footer mini** — condensed auth footer (sign-in / sign-up links) added to public-page footer.
- **Terminology: "calls/minute" in rate-limit copy.** Two FAQ entries updated; pricing tier cards use consistent "calls/min" abbreviation.
- **Plugin content split.** Plugin documentation separates `odoo-semantic-mcp` (server connection) from `odoo-semantic-skills` (skill routing); promo page highlights MIT license for the client plugin.
- **Fixed: billing double-provision race (advisory lock).** `src/billing/provisioning.py` wraps `provision_or_upgrade` in a session-level Postgres advisory lock keyed on `(ns, subscription_id)` — closes the scan-B double-provision race where two concurrent webhook events for the same subscription could both pass the `api_key_id IS NULL` check before either committed.
- **Fixed: `connect_timeout` hot-path.** Database connection timeout no longer blocks the MCP request hot-path on cold-start.
- Lint / ruff fixes (no behaviour change).

### Added — Admin Settings category: support (feat/site-pricing-ux, PR #223)

- Admin Settings UI adds a **Support** category exposing `support.helpdesk_url` (the 28th catalogue entry). Admins can set the helpdesk URL at runtime without redeploy; the public `GET /api/site-config` endpoint exposes it to anonymous visitors.

---

### Added / Changed / Security — Billing & admin follow-ups from PR #219 (fix/issue-220-billing-followups)

Resolves issue #220 (three follow-ups deferred from PR #219), shipped as one PR.
Tool count stays **24** (web-UI / test only; no MCP tool-surface change).

- **Security (#2) — step-up MFA on plan-assignment routes.** `PATCH
  /api/admin/api-keys/{key_id}/plan` and `PATCH /api/admin/users/{user_id}/plan`
  now require `require_admin_with_fresh_mfa` (was plain `require_admin`),
  matching entitlement grant/revoke/update and plan price/quota edits — assigning
  a paid plan is entitlement-sensitive. Frontend `_api-keys-overrides-island.tsx`
  and `users.astro` wrap the plan fetch in `withStepUp(...)` so a stale-MFA admin
  gets the step-up modal instead of a dead 403. Guarded by FastAPI
  dependency-tree introspection tests (fail if the dependency is downgraded).
- **Admin UX (#1) — `/admin/entitlements` CRUD UI.** New Astro page +
  `SubscriptionsTable.astro` + `_entitlements-island.tsx` for the existing
  Entitlement Activation API (list / grant / revoke / update); all mutations go
  through `withStepUp` (backend requires fresh MFA). Adds the `Entitlements` nav
  entry (`AdminLayout`) and an admin-only middleware guard for
  `/admin/entitlements*`. No backend route changes.
- **Maintainability (#3) — single source of truth for tool/resource count.**
  New `site/src/lib/constants.ts` (`TOOL_COUNT`, `RESOURCE_COUNT`); the six
  hardcoded "24 tools / 7 resources" strings on the marketing pages (Hero,
  InstallSnippets, index, pricing) now import it. `tests/test_tool_count_sync.py`
  asserts the constants match the live MCP surface (`mcp._tool_manager._tools`,
  `mcp._resource_manager._templates`) so drift fails CI. Landing page stays
  static (`prerender = true`); no `/health` / SSR change.

### Added — M10B P1 billing: Entitlement Activation API + Polar webhook + claim-on-login (feat/m10b-p1-billing)

- **Migration `m13_014_billing_p1.sql`** (required on deploy). Three schema additions, all
  idempotent (`IF NOT EXISTS` + guarded `DO` blocks):
  - `plans` gains commercial pricing columns: `price_cents` **BIGINT** (upgraded from INTEGER;
    VND whole-units can exceed INT4 2.1B max), `currency` (with ISO-3-letter `CHECK ~ '^[A-Z]{3}$'`),
    `billing_interval` (CHECK: `free/monthly/annual/one_time`), `trial_days`, `is_archived`.
  - `subscriptions` table — commercial-only, integer FKs (`plan_id→plans`,
    `claimed_user_id→webui_users`, `api_key_id→api_keys`, `tenant_id→tenants`),
    `buyer_email` snapshot (claim-on-login anchor), `UNIQUE(source, external_ref)` composite key
    (vendor idempotency key; composite so the same Polar order ID can appear across future vendors
    without collision), `currency` (with ISO-3-letter `CHECK ~ '^[A-Z]{3}$'`),
    `amount_cents` **BIGINT**, `last_event_at TIMESTAMPTZ` (monotonic guard — out-of-order
    webhook events are dropped when their timestamp is older than the stored value),
    status/seats/source/money-snapshot/timeline columns. NO per-row limit columns —
    limits live only in `plans`, resolved via `plan_id` at runtime.
  - `billing_webhook_events` idempotency ledger — `(vendor, event_id)` UNIQUE; every webhook
    attempt recorded with `signature_valid` flag, `processed_at`, `processing_error`.
  - `osm_reader` SELECT grants on both new tables (in-migration, pg_roles-guarded).
- **Pricing seed (in-migration, idempotent):** Free quota bumped 100 → 200 calls/month; plan
  pricing set: Free $0, Pro $19/seat/month, Team $39/seat/month.
- **Vendor-agnostic Entitlement Activation API** (`src/billing/activation.py`,
  `src/db/subscription_registry.py`). `EntitlementGrant` frozen dataclass uses integer `plan_id`
  (never a text slug). `grant_entitlement` / `update_entitlement` / `revoke_entitlement` are the
  sole writers of subscription state; both the admin API and the Polar webhook call through them.
  On revoke/cancel: linked API key downgraded to `free` + middleware plan cache flushed immediately
  via `_cache_invalidate_by_key_id`.
- **Admin Activation API** (`src/web_ui/routes/entitlements.py`):
  - `POST /api/admin/entitlements` — grant an entitlement (resolve plan_id from slug server-side,
    `@audit_action("entitlement.grant")`).
  - `POST /api/admin/entitlements/{external_ref}/revoke` — cancel + downgrade.
  - `PATCH /api/admin/entitlements/{external_ref}` — update plan/status/seats/period.
  - `GET /api/admin/entitlements` — list / search subscriptions.
  - Mutating routes (`POST` grant, `POST` revoke, `PATCH` update) require
    `require_admin_with_fresh_mfa` (DB-sourced + MFA step-up, ADR-0026/ADR-0043). Read-only
    `GET` (list) uses plain `require_admin`. All mutating routes carry `@audit_action` (ADR-0021).
- **Polar.sh webhook sink** (`src/web_ui/routes/webhooks.py`):
  - `POST /api/webhooks/polar` — public route (auth-exempt via `_EXEMPT_EXACT`), HMAC-verified
    using Standard Webhooks spec (base64 HMAC-SHA256 over `"{id}.{timestamp}.{body}"`; `whsec_`
    prefix stripped + base64-decoded). **Fail-closed:** missing `POLAR_WEBHOOK_SECRET` → 503.
    Idempotent: `billing_webhook_events (vendor, event_id)` UNIQUE deduplicates Polar retries.
    Bad signature → 400 + ledger row `signature_valid=FALSE`, not processed. Per-IP rate-limit
    via `billing.webhook_rate_limit_rpm` app_setting.
  - Product→plan resolution via `billing.polar_product_map` (JSON app_setting, hot-reload ≤60s).
  - Handled events: `subscription.created/active/updated/canceled/revoked`, `order.paid/refunded`.
  - **`recurring_interval` dual-path extraction:** reads `data.recurring_interval` first; falls back
    to `data.price.recurring_interval` for older Polar payloads that nested it in the price object.
    `day`/`week` tokens are normalised to `monthly` (safe fallback — no day/week product sold today).
    `null` → `one_time`. Mapping: `month→monthly`, `year→annual`.
  - **Status normalisation:** Polar `unpaid` maps to `expired` (definitive payment failure);
    `ended`/`incomplete_expired` also map to `expired`.
  - **Transient-vs-permanent error routing (money-safety):** `IntegrityError` / `CheckViolation` /
    `ValueError` (bad data that will never succeed) → mark event processed + return **200** so Polar
    stops retrying a poison event (permanent). `OperationalError` / DB pool timeout / any other
    exception → do NOT mark processed + return **5xx** so Polar retries later (transient). Failed
    events are always recorded in the ledger `processing_error` for ops investigation.
  - **Self-heal / reprocess:** a webhook event that was NOT previously marked processed (crash
    mid-flight) is re-dispatched on the next delivery attempt; already-processed events are
    deduped and return 200 immediately.
- **Public `GET /api/plans`** — returns active (non-archived) plans with new pricing columns for
  the pricing page; no auth required.
- **Claim-on-login provisioning** (`src/billing/provisioning.py`). `claim_subscription_for_user(
  user_id, email)` runs best-effort (never raises into auth) at three verified-email call sites:
  email-verify (`routes/signup.py`), OAuth login (`routes/oauth.py`), password login
  (`routes/login.py`, only when `email_verified=TRUE`). Finds unclaimed active subscriptions for
  the buyer email, upgrades the user's existing free API key in-place, links subscription to user
  + key, flushes plan cache.
- **3 new `billing.*` Tier-1 settings** in `src/settings_registry.py` (→ 19 Tier-1 settings
  total): `billing.polar_product_map` (struct, default `{}`), `billing.webhook_tolerance_seconds`
  (int, default 300), `billing.webhook_rate_limit_rpm` (int, default 120).
- **`POLAR_WEBHOOK_SECRET`** added to `src/web_ui/config.py` (env var, fail-closed → 503 if
  absent when the webhook route is called).

> **Tool count stays 24.** All billing changes are web-UI / webhook layer only. No new MCP tools.
> **Migration m13_014 required on deploy.** Set `POLAR_WEBHOOK_SECRET` in `webui.env` / systemd
> BEFORE the webhook route goes live. Set `billing.polar_product_map` in Admin Settings
> post-deploy. Re-run `ops/rls_create_osm_reader.sql` if not relying on the in-migration grant.
> **FLAG:** Polar webhook header names / `whsec_` encoding / event-type spellings / payload field
> paths must be confirmed against live Polar docs before production (constants in
> `src/billing/polar.py`).

### Added — M10B P1 billing completion: schema hardening + self-serve cancel + admin config + legal + dashboard (feat/m10b-p1-billing W1-W6)

- **Migration `m13_014_billing_p1.sql` extended** — all W1 schema additions are now gộp vào
  m13_014 (single migration for the entire billing schema, easier deploy + review). Sections 6-8
  add the following on top of the original P1 schema (sections 1-5):
  - **Section 6 — cancel_at_period_end + per-currency prices (formerly m13_015)** (idempotent):
    - `subscriptions.cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE` — UI/state signal for
      voluntary cancel-at-period-end; actual period-end downgrade driven by the Polar
      `subscription.canceled` webhook.
    - `plans.prices JSONB NOT NULL DEFAULT '{}'` — per-currency price map (additive alongside
      scalar `price_cents/currency`). Example: `{"USD": 1900}`. Seeded (guarded — only when
      `prices='{}'`): Pro `{"USD":1900}`, Team `{"USD":3900}`, Free/Unlimited `{"USD":0}`.
      **Multi-currency display deferred to P2;** VND key removed from seed (the `prices` JSONB
      column is designed to hold future currencies — add a VND key when a VND pricing tier is
      decided).
  - **Section 7 — signup consent (formerly m13_016)** (idempotent):
    `webui_users.terms_accepted_at TIMESTAMPTZ` — auditable proof-of-consent. `NULL` = legacy
    (grandfathered). Non-NULL = timestamp of checkbox acceptance at signup (password or OAuth).
    Required by PDPL 91/2025 + card-network requirements.
  - **Section 8 — drop waitlist plan CHECK (formerly m13_017 draft; file number reused by PR #224 for CRD consent — see [Unreleased] entry above)** (idempotent):
    Drops the hard-coded `CHECK (plan IN ('free','pro','team'))` from `waitlist_emails` (m13_008
    artefact). Waitlist plan validation is now DB-derived (`_public_plan_slugs` queries
    `plans WHERE is_public=TRUE AND is_archived=FALSE`). No replacement constraint.
- **Vendor-generic webhook pipeline** (`src/billing/webhook_pipeline.py`):
  `WebhookAdapter` frozen dataclass + `run_webhook_pipeline` function encapsulate the full
  13-step processing order (rate-limit, fail-closed secret check, signature verify, ledger
  record, dedup, event-action map, plan resolution, grant/update/revoke dispatch,
  mark-processed) in vendor-agnostic code. The Polar handler is the first adapter. A second
  vendor (Paddle/ERP) is ~25 lines of glue + a route — no pipeline duplication.
- **Vendor-neutral slug helper** (`src/billing/_db.py`): `slug_to_plan_id(slug, conn)` —
  fully parameterised `plans.id` resolver used by all adapters. No SQL injection vector.
- **`src/billing/__init__.py` re-exports cleaned** to vendor-neutral surface only; vendor
  adapters imported namespaced.
- **Self-service cancel-at-period-end** (owner decision: no refund, access to period end):
  - `src/billing/polar_api.py` — outbound Polar REST client (`httpx`, `POLAR_API_KEY`,
    `billing.polar_api_base`). Fail-closed: absent key → `PolarApiNotConfigured` (HTTP 503 +
    portal URL); non-2xx / transport → `PolarApiError` (HTTP 502). Cancel path:
    `PATCH {base}/v1/subscriptions/{id}` with `{"cancel_at_period_end": true}`.
    **FLAG: confirm endpoint + payload against live Polar docs before go-live.**
  - `activation.revoke_entitlement(voluntary=True)` — schedules `cancel_at_period_end`;
    leaves `status='active'`; does NOT downgrade key. `voluntary=False` (default) → immediate
    downgrade (unchanged).
  - `GET /api/account/subscription` — returns active subscriptions with `plan_slug`,
    `plan_name`, `cancel_at_period_end`, `current_period_end`, `manage_url` (Polar portal).
  - `POST /api/account/subscription/cancel` (`@audit_action`) — calls Polar API first; local
    flag set ONLY on Polar success. 503 + `portal_url` when `POLAR_API_KEY` absent; 502 on
    Polar error (local flag not set, no false "cancelled" confirmation).
- **Admin plan price editing**: `PATCH /api/admin/plans/{slug}` (`PlanPatch`) now accepts
  `price_cents`, `currency`, `billing_interval`, `trial_days`, `prices` (per-currency map),
  and `is_archived`.
- **8 new `billing.*` Tier-1 settings** in `src/settings_registry.py` (total billing settings:
  11; total catalogue entries: 28 — including `support.helpdesk_url` added in PR #223):
  `billing.free_plan_slug` (default `"free"`),
  `billing.unlimited_sentinel_slug` (default `"unlimited"`),
  `billing.team_plan_slug` (default `"team"`),
  `billing.team_min_seats` (default `3` — **enforced** at `grant_entitlement`; `ValueError` →
  HTTP 422 on admin API; webhook records in ledger `processing_error`),
  `billing.polar_portal_url` (default `"https://polar.sh/"`),
  `billing.polar_api_base` (default `"https://api.polar.sh"`),
  `billing.paid_checkout_enabled` (default `False` — gates paid CTA on `/pricing` + legal pages),
  `billing.polar_checkout_url_map` (default `{}`).
- **Legal pages** (`/terms`, `/refund`, `/privacy`) — Astro static pages with DRAFT badge.
  Stance: no-refund + cancel-at-period-end. All three pages marked "DRAFT — pending legal
  review"; `paid_checkout_enabled` was to remain `False` until legal sign-off + KYB complete.
  **(Update: legal sign-off done per PR #224 (DRAFT removed 2026-06-01); the flag was subsequently
  flipped to `true` in prod (2026-06) — Polar KYB + cancel-endpoint/webhook confirmation still pending.)**
  Footer links to all three pages.
- **Required signup consent checkbox** — disables submit until checked (client-side guard).
  Backend records `terms_accepted_at = NOW()` in `webui_users` for both password signup
  (`routes/signup.py`) and OAuth account-creation (`routes/oauth.py`).
- **`/account/billing` dashboard page** — auth-gated Astro page + `BillingDashboard` React
  island. Displays plan name, status, seats, renewal/period-end date, `cancel_at_period_end`
  state, Polar portal link, and a cancel button (`POST /api/account/subscription/cancel`).
- **`/pricing` data-driven** (`prerender=false`) — fetches `GET /api/plans` at SSR time for
  live prices (USD per `plans.prices`; multi-currency display deferred to P2). Checkout CTA
  gated by `billing.paid_checkout_enabled`. Usage counter auto-refreshes every 60s.

> **Tool count stays 24.** All W1-W6 completion changes are schema / web-UI / webhook /
> Astro layer only. No new MCP tools.
> **Migration m13_014 is the single migration required for M10B P1 billing** — it covers all
> billing schema (W1 schema additions are gộp vào m13_014; the previously separate draft files
> m13_015/m13_016/m13_017 were merged into m13_014 and do not exist as separate files for this PR).
> **[SUPERSEDED]** m13_015/m13_016 were subsequently re-created by PR #223 (`plans.pricing_model`
> and `plans.min_seats`), and m13_017 was re-created by PR #224 (CRD withdrawal consent:
> `subscriptions.buyer_type` + `withdrawal_waiver_accepted_at`). All three files now exist in the
> repo and are applied in prod. See PR #223 / PR #224 entries below.
> (m13_017 file number subsequently reused by PR #224 for CRD withdrawal consent — see [Unreleased] entry above)
> **PR #223 adds NEW migrations m13_015 (`plans.pricing_model`) and m13_016 (`plans.min_seats`)**
> using the now-available file numbers. Deploy order: m13_014 → m13_015 → m13_016.
> **PR #224 adds NEW migration m13_017 (`subscriptions.buyer_type` + `withdrawal_waiver_accepted_at`).**
> Full deploy order: m13_014 → m13_015 → m13_016 → m13_017.
> Set `POLAR_API_KEY` in `webui.env` / systemd for the self-service cancel route.
> **Legal pages CEO-signed (DRAFT removed, PR #224, 2026-06-01).** External counsel review
> recommended post-launch. Enabling live paid sales: admin set `billing.paid_checkout_enabled=true`
> + configure `billing.polar_checkout_url_map` after Polar KYB.
> **FLAG:** Polar cancel endpoint/payload must be confirmed against live Polar docs; constants
> in `src/billing/polar_api.py` and `src/billing/polar.py`.

### Added — OAuth deep-link return + avatar dropdown + account UX (feat/webui-oauth-avatar-uiux)

- **OAuth `?return=` deep-link threading.** Google/GitHub callbacks now honour a
  `?return=<path>` query param on `/login` and `/signup`. The path is stored in a
  single-use `oauth_return` cookie (strict same-origin safe-path validation — no open
  redirect), consumed by the callback and discarded. Closes deferred item from PR #214.
- **Avatar user-menu dropdown (all 3 layouts).** Authenticated header now shows a
  user avatar button that opens a consolidated personal-actions menu: API Keys,
  Repositories, Usage, Security/2FA, Change Password; role-gated entries for Admin
  Dashboard + Admin Settings (admin only) and Tenant Settings (tenant_admin only);
  Logout at the bottom. Logout removed from bottom-left sidebar across all 3 layouts.
- **In-session change-password page (`/account/change-password`).** New page + React
  island + `POST /api/auth/change-password` endpoint (requires valid session, enforces
  `auth.password_min_length` + common-pw blocklist, re-auths session on success).
- **Account-scoped 2FA page (`/account/security`).** Dedicated page for TOTP
  enroll/disable + backup-code regeneration, accessible to all authenticated users
  (previously only reachable deep in the admin settings flow).
- **Mobile sidebar drawer (hamburger toggle)** added to admin, account, and tenant
  layouts. Sidebar collapses to a hidden drawer on small screens and slides in/out via
  hamburger button; JS-free CSS approach, zero dependency.
- **Skip-to-content links** added to all 3 app layouts and the public `BaseLayout` for
  keyboard/screen-reader navigation (WCAG 2.4.1).
- **`viindoo-danger` colour token** (`#C0331F` / Tailwind `bg-viindoo-danger`) added to
  the design-token layer for destructive-action buttons and error states.
- **`/bootstrap` discoverability links.** Persona dev card now links to the install page;
  install page links back to `/bootstrap`. Increases organic discovery for self-hosted
  admins landing on the bootstrap page.
- **`/api/auth/verify` now returns `email` + `is_tenant_admin`.** Extends the verify
  response payload so Astro SSR middleware and client islands can surface user-specific
  UI without an extra round-trip. Tool count stays **24** (web-UI only; no new MCP
  tools).

### Changed — OAuth deep-link return + avatar dropdown + account UX (feat/webui-oauth-avatar-uiux)

- **Logout moved from bottom-left sidebar into the avatar dropdown** across admin,
  account, and tenant layouts (consistent with the consolidated personal-actions menu
  described above).
- **Pricing page reconciled to the single unified Free plan.** Removed obsolete
  grandfathered-tier copy left from the pre-PR-#214 plan structure; page now matches the
  live `free` plan limits (100 calls/month, 30 rpm).
- **Footer/landing/install "GitHub" links now point to the public `odoo-mcp-client`
  repo** with a "Contribute" CTA. The server repo (`odoo-semantic-server`) is going
  private; client tooling repo remains public and is the right destination for
  community-facing links.
- **Nav emoji icons replaced with SVGs** for all sidebar nav items and the header
  branding mark. Eliminates font-fallback rendering differences across OS/browser.
- **Version string bumped to v0.13.1** in `site/src/lib/constants.ts` (`SITE_VERSION`) and the FastAPI
  app version header.

### Fixed — OAuth deep-link return + avatar dropdown + account UX (feat/webui-oauth-avatar-uiux)

- **WCAG-AA contrast on persona cards + repo-table focus rings + footer meta.** Persona
  cards previously failed SC 1.4.3 (contrast < 4.5:1 on body copy). Focus rings on the
  repo table action buttons did not meet SC 1.4.11 (UI components, 3:1). Footer
  meta-links used `gray-400` on dark — now `gray-300`. Lighthouse accessibility score
  reaches **100 on the landing page** post-fix.
- **`<main>` landmark added to public `BaseLayout`.** Previously absent, causing
  screen-reader users to have no main-content landmark on landing, pricing, and
  bootstrap pages (WCAG 1.3.1 / technique H69).
- **`forgot-password` already-authed redirect is now role-aware.** Authenticated admins
  who landed on `/forgot-password` were double-bounced (admin → `/login` → admin). Now
  redirected directly to the correct role destination via `auth-landing.ts`.
- **Toast/flash banners announce via `role=status` / `aria-live="polite"`.** Previously
  silent to AT; status messages are now surfaced to screen readers without interrupting
  the reading flow.
- **Login button casing consistency.** "LOGIN" / "Log In" / "Sign In" variants
  standardised to "Sign in" across all auth pages.

> **Tool count stays 24.** All changes in this PR are web-UI/auth layer only. No new
> MCP tools, no database migration.

### Changed — Free-plan consolidation + auto-onboarding (fix/auth-ux-oauth-cache-plans)

- **Admin/CLI keys moved to `unlimited` plan; `free-grandfathered` plan deleted.** Migration `m13_013_consolidate_free_plans.sql`
  repoints all `free-grandfathered` API keys (6 internal/admin/CLI keys) to the `unlimited` plan
  (ADR-0041 D5 SSOT), then deletes the legacy `free-grandfathered` plan row. New signups continue to
  land on the public `free` plan (100 calls/month, 30 rpm).
- **Auto-onboarding for new signups:** Both password + OAuth signups auto-assign the `free` plan and
  auto-mint one API key (auto-generated name `auto_{user_id}_{timestamp}`). Landing post-login points
  users to `/account/api-keys` to see their key. Closes onboarding friction gap.
- **OAuth session cookie SameSite: Strict → Lax.** Fixes Google sign-in on Windows IE-compat cookie
  handling — same-site Strict blocks third-party-initiated cross-site POST redirects (Google's callback
  to `POST /admin/auth/google/callback`). Changed to Lax per OWASP: allows top-level navigations,
  blocks auto-submitted forms. Backward-compatible with existing sessions.
- **Authenticated SSR pages now send `Cache-Control: no-store`.** Astro SSR renders user state
  (admin dashboard, tenant settings); bfcache could replay a stale page after the user logs out.
  Response header disables bfcache on authenticated routes. Logout endpoint also sends
  `Clear-Site-Data: *` to purge stored session from browser storage.
- **Role-aware post-login landing via `site/src/lib/auth-landing.ts`.** Helper directs users to
  `/admin/` (admin), `/account/api-keys` (customer), or `/account/repos` (tenant owner) based on
  `is_admin` flag. `is_admin` now returned in login/oauth/verify API responses; middleware role-routing
  edge cases fixed to prevent redirect loops. Tool count stays **24**; no backend/schema change.

### Changed — Auth flow unification (feat/m10b-auth-unify)

- **`/login` is now the canonical login page.** `/admin/login` returns HTTP 301 → `/login`
  (GET-only shim, preserved for backward compat). Astro middleware, nginx, and `/account/*`
  return-redirects all bounce unauthenticated requests to `/login`. OAuth init + callback paths
  `/admin/auth/*` are **unchanged** (no provider-console reconfig).
- **OAuth Google/GitHub buttons added to `/signup`.** Previously only on the login page; a shared
  verb-aware `OAuthButtons` component now surfaces them on both pages. A cookie `oauth_from`
  distinguishes login- vs signup-origin so the callback returns the user to the right place.
- **Shared `AuthLayout`** for login + signup eliminates duplicated structure; "Admin Login" wording
  dropped, standardized to "Sign in". Includes a 22-item UX/a11y pass.

### Security — Reset-password policy + TOCTOU guard (feat/m10b-auth-unify)

- **Password policy enforced on `POST /api/auth/reset-password` (FE + BE).** Min-length
  `auth.password_min_length` (default 12) + common-password blocklist; the `/reset-password` page
  mirrors validation client-side for immediate feedback. Weak passwords return HTTP 400.
- **Reset token no longer burned on a rejected weak password.** `verify_password_reset_token` peeks
  the token without consuming it, and the consume path is wrapped in `SELECT ... FOR UPDATE` to close
  a TOCTOU window — a user can retry the same token with a strong password and succeed.
- Tool count stays **24**. No database migration.

### Fixed — Admin Settings deploy bugs: osm_reader sequence grant + CLI dotenv (fix/admin-settings-grants-dotenv)

- **BUG CLASS A — incomplete osm_reader grant (missing SEQUENCE USAGE).** `osm_reader`
  had `INSERT` on `app_settings` (PR #209) but lacked `USAGE` on its backing BIGSERIAL
  sequence `app_settings_id_seq`. Postgres evaluates the `id` column default
  (`nextval('app_settings_id_seq')`) BEFORE the `ON CONFLICT DO NOTHING` check, so the
  MCP `bootstrap_settings_safe()` catalogue UPSERT failed at startup with
  *"permission denied for sequence app_settings_id_seq"*. Fixed in BOTH
  `migrations/m13_010_app_settings.sql` (inside the existing `pg_roles`-guarded grant
  block) and `ops/rls_create_osm_reader.sql` (SSOT), with the stale comment claiming
  "no sequence is needed" corrected. **Audit:** `app_settings_id_seq` is the ONLY
  sequence `osm_reader` was missing — `app_settings_history` / `ee_modules` / `patterns`
  are SELECT-only (no INSERT -> no sequence USAGE).
- **BUG CLASS B — CLI entry points missing `config.init_dotenv()` (ADR-0031).** Three
  DB/env-reading mains did not bootstrap `.env`, so on a fresh box `PG_DSN` resolved to
  an unconfigured fallback and the process authenticated as the wrong user.
  `ops/backfill_patterns.py::main()` was the PRIMARY offender (caused the live backfill
  auth failure during the Admin Settings deploy); also fixed
  `src/indexer/__main__.py::main()` and `src/indexer/seed_patterns.py::main()`. Each now
  calls `config.init_dotenv()` as the first action of `main()`, mirroring
  `src/db/migrate.py::main()` (ADR-0031: `main()`-only, never at module import).
- **Tests.** `tests/test_migration_m13_010.py` gains `has_sequence_privilege` +
  end-to-end `SET ROLE osm_reader` INSERT assertions; new
  `tests/test_cli_init_dotenv.py` is a deterministic AST regression guard for class B.
- **Migration strategy / prod.** No prod redeploy or re-migrate needed after merge:
  prod was hotfixed live (sequence grant applied), and yoyo keys on the migration-id
  hash so the edited `m13_010` file will not re-run. Web-UI/tool surface unchanged —
  **tool count stays 24**.

### Fixed — MFA step-up freshness: permanent 403 on all fresh-MFA-gated routes (fix/mfa-step-up-freshness)

- **Root cause:** `request.session["mfa_verified_at"]` was READ by both `require_admin_with_fresh_mfa`
  (FastAPI dependency in `src/web_ui/auth.py`) and the inline gate in `tenant_settings.py`, but
  was **never written** anywhere in the application. The DB column `active_sessions.mfa_verified_at`
  (migration `m9_005`) also existed but was never populated. Result: every admin route gated by
  fresh-MFA (admin settings incl. signup toggle, plans, EE-modules, patterns; restore endpoint)
  returned `403 "Fresh MFA required"` permanently.
- **Why unnoticed:** `is_test_bypass_active()` short-circuits the fresh-MFA gate under pytest
  (`WEBUI_AUTH_DISABLED=1 + PYTEST_CURRENT_TEST`), masking the missing write in all test runs.
- **Fix:** `totp_login` now writes `request.session["mfa_verified_at"] = time.time()` **and**
  `UPDATE active_sessions SET mfa_verified_at = NOW()` on successful MFA login. Shared helper
  `_check_mfa_freshness(request)` de-duplicates the gate logic between `require_admin_with_fresh_mfa`
  and `tenant_settings.py`.

### Added — MFA step-up freshness (fix/mfa-step-up-freshness)

- **`POST /api/auth/totp/step-up`** — new endpoint for mid-session MFA re-verification. Requires a
  valid session, re-verifies a TOTP or backup code, rate-limited (same per-user counter as
  `totp_login`), sets `session["mfa_verified_at"]` + `active_sessions.mfa_verified_at` on success.
  Audited via `@audit_action("user.login.mfa")`. Returns `403 {error: "mfa_not_enrolled"}` when no
  TOTP is configured.
- **`auth.mfa_freshness_seconds` setting** — new Tier-1 runtime setting (default 300, min 60,
  max 3600, category auth) in `SETTINGS_CATALOGUE` (ADR-0042). Read via `get_mfa_freshness()`
  helper (mirrors `get_session_ttl()`); fallback constant `MFA_FRESHNESS_SECONDS=300` preserved.
  Tier-1 settings count bumps 15 → **16**.
- **`StepUpMfaModal` + `withStepUp()` frontend** — React island detects `403 "Fresh MFA required"`
  sentinel, prompts admin for TOTP code, POSTs to `step-up`, retries original action once on
  success. All admin action islands that trigger fresh-MFA-gated routes are wrapped via
  `withStepUp`. Web-UI only — **tool count stays 24**.
- **ADR-0043** — concretely specifies the `mfa_verified_at` write contract, step-up endpoint
  contract, runtime-configurable window, audit taxonomy, and frontend UX. Supersedes the
  implied-but-unspecified step-up in ADR-0019 and ADR-0022.

### Fixed — UI contrast / accessibility: light-first theme inversion (fix/ui-contrast-light-first)

- **Root cause (systemic):** `site/src/styles/global.css` set `html { color: #E6F2F4; background: #07131A }`
  as the site-wide default — light text on dark. But ~27 app pages (admin/account/tenant/auth) are
  LIGHT surfaces, and Tailwind Preflight forces `input/select/textarea { color: inherit }`, so every
  form control inherited #E6F2F4 on a white background = **1.14:1 (invisible)**. Native `<select>`
  closed values were invisible until OS hover-highlight. **0/97 inputs** set an explicit text colour.
- **Theme inversion:** `html` now defaults to LIGHT (`color: var(--viindoo-dark)`, `background: #fff`);
  dark is opt-in via `html.theme-dark`, applied by a new `theme` prop on `BaseLayout` (default `light`).
  The 4 marketing pages (`index`, `pricing`, `benchmarks`, `bootstrap`) pass `theme="dark"`. Footer is
  theme-aware.
- **A11y tokens (verified WCAG):** added `--viindoo-primary-text` `#00747F` (5.52:1 on white) for cyan
  used as link/body text on light surfaces; bumped `--viindoo-on-dark-dim` `#5A7782 → #7E9BA6`
  (6.38:1 on `bg-0`). Mirrored in `tailwind.config.mjs`.
- **Surface fixes:** `text-white` on `bg-viindoo-primary` (2.33:1) → `text-viindoo-bg-0` (8.06:1) across
  ~16 buttons/islands; cyan links/badges → `text-viindoo-primary-text` / `text-gray-700`; focus rings
  `ring-viindoo-primary` → `ring-viindoo-primary-deep` (≥3:1 per SC 1.4.11); native inputs given
  explicit `text-gray-900 bg-white`; `RepoTable` "Index All" button white→`text-viindoo-bg-0`
  (3.13/2.33 → 6.0/8.06). `reset-password` violet button normalised to brand.
- **Verified PASS, intentionally unchanged:** `gray-400`-on-dark (6.99:1), `blue-600`/`violet-600`/
  `viindoo-secondary` + white buttons (5.17–6.99:1), `InstallSnippets` tabs (marketing dark-only).
- **Verification:** `pnpm build` green; chrome-devtools render-verify of `/admin/login`, `/signup`
  (typed text dark/visible), `/pricing` (marketing still dark). Web-UI only — **tool count stays 24**,
  no backend/schema change.

### Added — M10B P0-ext: RBAC + Quota + UI (4 use cases, feat/m10b-p0-rbac-quota-ui)

- **Migration m13_009** — seed plan `'unlimited'` (quota=0, rpm=0, is_public=FALSE) + add
  `api_keys.rate_limit_override` + `api_keys.quota_override` columns (nullable INT, CHECK >=0).
  Idempotent (`ON CONFLICT DO NOTHING` + `IF NOT EXISTS` guards). ADR-0041 D1/D4/D5.
- **Middleware** — `_resolve_effective_rpm` / `_resolve_effective_quota` helpers route via plan
  slug (`'unlimited'` SSOT per ADR-0041 D5) + per-key overrides. RPM=0 bypass guard for
  unlimited slug. Override `0` = explicit zero allowed (NOT unlimited). Headers
  `X-Quota-Limit` emits `"unlimited"` sentinel when bypass active.
- **API** — `PATCH /api/admin/api-keys/{key_id}/plan` (body: plan_id + nullable overrides;
  `@audit_action` `api_key.set_plan`; cache invalidate). `PATCH /api/admin/users/{user_id}/plan`
  (cascade to all keys; `user.set_plan_cascade`). `POST /api/api-keys/{key_id}/reactivate`
  (admin unconditional, owner-guarded; `api_key.reactivate`). `GET /api/admin/plans` (full
  catalogue incl. `is_public=FALSE`).
- **UI admin** — `/admin/api-keys`: Plan column with inline dropdown + Overrides modal (React
  island) + Reactivate button on inactive-keys table. `/admin/users`: "Set plan for all keys"
  cascade helper per row. `/admin/tenants`: inline repo + profile assignment widget in detail
  panel.
- **UI account** — `/account/api-keys`: Reactivate button on inactive keys. `/account/usage`:
  upgrade hint copy directing paying users to admin until P1 self-serve ships.
- **Docs** — ADR-0041 (unlimited plan + key overrides); ADR-0039 P0-ext amendment; runbook
  §"Plan changes" (admin upgrade flow + cache invalidation sanity + audit log verification);
  CHANGELOG; TASKS.md.

### Notes — M10B P0-ext

- Tool count stays **24**.
- Migration m13_009 required (`python -m src.db.migrate`).
- M10B P1 (Polar.sh adapter + Entitlement Activation API + subscriptions table) still deferred.
- `_PLAN_CACHE` cross-worker propagation 300s TTL applies after PATCH plan operations — see
  runbook §Plan changes §Cache invalidation sanity for operator guidance.
- W-5 known gap: `GET /api/api-keys` does not yet return `plan_id` + overrides; Plan dropdown
  pre-selection blank on page load. Follow-up tracked in TASKS.md.

### Fixed — M10B P0-ext

- Middleware `X-Quota-Limit` header now emits `"unlimited"` sentinel on both
  the success and monthly-429 paths when `plan_info.slug == "__fallback__"`,
  matching the dual-slug bypass in `_check_monthly_quota` (R-6-A). Previously
  the header emitted `"0"` during a Postgres outage even though the request
  was bypassed (observability/enforcement symmetry gap surfaced in R-8 review).
- Middleware 429 response body now redacts internal sentinel plan slugs
  (e.g. `__fallback__`) - they were enforcement discriminators, never
  intended as user-visible plan labels. RPM-429 path was the live leak
  (reachable during Postgres outage); monthly-429 path is defensive
  (structurally unreachable for fallback per L257 short-circuit, pinned
  by regression test).
- Migration `m13_009` header comment updated: removes the stale "W-2 ships
  the bypass guard / do not assign until W-2 lands" warning (W-2 already
  shipped in this PR) and anchors the sentinel semantics to ADR-0041 D5.

### Changed — Post-PR-#200/#204 cleanup

- Backup format: `pg_dump` now writes `postgres.dump` (`-F custom -Z 6`); restore auto-detects (psql for legacy `.sql`, `pg_restore` for `.dump`). ADR-0018 updated. (TD-1)
- Backup retention: `--keep-bundles N` (default 14), `OSM_BACKUP_KEEP` env override. Prevents `/var/backups` unbounded growth. (new finding)
- Neo4j: `docker-compose` env adds `NEO4J_dbms_security_auth__max__failed__attempts=10` (was default 3). Takes effect after next prod container recreate. (TD-4)
- Test harness: `tests/conftest.py` Priority 2 fallback guard against accidental prod-Neo4j collision. New ADR-0040. (TD-2)
- Version: `0.11.1` → `0.13.1` (sync with CHANGELOG state). (FU-4)

### Added — Onboarding UX + ops

- Onboarding UX: forgot-password e2e (backend + UI + login-page link); landing nav adds `/pricing`; `/login` canonical alias; `/login` renders `?error=` banner (formerly `admin/login` — now 301-redirects to `/login`, see auth-unify entry above). (Wave 1D)
- Docs: 3 new runbooks (`nginx-ratelimit`, `offsite-backup`, `neo4j-container-recreate`); `ops/` promotion of `regrant` + `nginx-patch` + offsite systemd template; deploy-logs archive for 2026-05-28 deploy.

## [0.13.1] — 2026-05-28 — Self-host waitlist + post-v0.13.0 cleanup (PR #204)

### Added

- `migrations/m13_008_waitlist_emails.sql` — `waitlist_emails` table (email UNIQUE, plan TEXT with CHECK enum, source TEXT, created_at TIMESTAMPTZ); index `waitlist_emails_created_at_idx` for admin reporting queries. ADR-0039 P1 precursor.
- `src/web_ui/rate_limit.py` — generic per-IP sliding-window rate limiter (asyncio.Lock; per-IP deques; `_prune_stale` for memory bounds; `TRUSTED_PROXY_CIDRS`-aware `get_client_ip`). Extracted for reuse by public endpoints that have no API key.
- `src/web_ui/routes/waitlist.py` — `POST /api/waitlist` endpoint: rate-limited (5 req/min per IP), duplicate-email ON CONFLICT DO NOTHING, admin email notify via SMTP, `Retry-After` header on 429. Replaces 3 Formspree/Google-Forms placeholders on the pricing page.
- `src/web_ui/email.py` — `send_waitlist_notify_email(submitter_email, plan)` helper (logs in dev mode; SMTP in prod).
- Pricing page (`site/src/pages/pricing.astro`) — self-hosted `/api/waitlist` form replaces 3 Formspree/Google-Forms iframes; handles 200/409/429 client-side with user-visible feedback.
- `tests/test_rate_limit.py` — 13 unit tests for per-IP sliding-window limiter + `TRUSTED_PROXY_CIDRS` XFF guard (T1–T6 base + T7–T9 proxy trust + T10–T13 CIDR edge-cases).
- `tests/test_m13_008_migration.py` — 9 migration tests (table schema, UNIQUE, idempotency, CHECK constraint rejects invalid plan, CHECK constraint accepts valid plans).
- `tests/test_waitlist_api.py` — 21 integration tests for `POST /api/waitlist` (happy path, duplicate, rate limit, Retry-After, admin notify, invalid payload).

### Added — Admin Settings Module (ADR-0042)

- Runtime configuration UI for 15 Tier-1 settings (auth + embedding + indexer + mcp)
  + 4 plan tiers + 16 EE modules + 115 patterns, no redeploy needed.
- `migrations/m13_010_app_settings.sql` — `app_settings` + `app_settings_history` tables
  with 3 partial unique indexes for scope x tenant; ADR-0042 storage layer.
- `migrations/m13_011_ee_modules.sql` — `ee_modules` table backfilled from
  `src/data/ee_modules.py` (16 rows); replaces hardcoded dict with DB-driven guard.
- `migrations/m13_012_patterns.sql` — `patterns` table for 115 curated patterns;
  backfill via `ops/backfill_patterns.py` (replaces `src/data/patterns.json`).
- `src/settings.py` — 3-tier resolver: L1 in-memory LRU (60s TTL, bounded 5000) →
  L2 Postgres → L3 code default from `SETTINGS_CATALOGUE`. Tenant override > system > default.
- `src/settings_registry.py` — `SETTINGS_CATALOGUE` with 15 Tier-1 keys, type/validation/
  restart-class/category metadata.
- `src/web_ui/routes/admin_settings.py`, `admin_plans.py`, `admin_ee_modules.py`,
  `admin_patterns.py` — 26 new HTTP routes under `/api/admin/*`.
- `src/web_ui/routes/tenant_settings.py` — per-tenant `quota.*` override endpoints (Phase 1).
- `site/src/pages/admin/settings/*.astro` + 5 React islands — admin settings UI with
  audit trail, undo last-10, reset-to-default, ≥50% drop warning for quota keys.
- `site/src/pages/tenant/settings/*.astro` + 1 React island — tenant quota self-service UI.
- `ops/backfill_patterns.py` — one-shot script to migrate 115 patterns from JSON → DB.
- Tenant admin self-service for per-tenant `quota.*` override (Phase 1).
- Audit trail + undo last-10 + reset-to-default for every mutation (ADR-0021 cross-link).
- MFA fresh gate (5 min) on destructive ops (ADR-0022).
- Bootstrap hook on process start auto-populates `app_settings` system rows (15 keys);
  `bootstrap_settings_safe()` is try/except non-blocking — falls back to code defaults.

### Fixed — Admin Settings

- `src/web_ui/routes/tenant_settings.py`: ON CONFLICT predicate now matches partial unique
  index (`AND tenant_id IS NOT NULL`); prior predicate silently fell back to full-table
  conflict resolution.
- `src/web_ui/routes/tenant_settings.py` reset: history row now records catalogue default
  value instead of NULL (NOT NULL constraint satisfied).

### Tool count
- Unchanged at 24 MCP tools. Admin Settings is web-UI-only — no new MCP tools added.

### Migration
Run `python -m src.db.migrate && python ops/backfill_patterns.py` after deploy.

### Fixed

- `src/web_ui/rate_limit.py get_client_ip` — now honours `TRUSTED_PROXY_CIDRS` guard (port from `login_attempts.py` pattern). XFF header is only trusted when TCP peer is in the configured trusted-proxy CIDR list. Default (empty list) → XFF never trusted, preventing IP spoof in bare-metal deployments.
- `migrations/m13_008_waitlist_emails.sql plan` column — added `CHECK (plan IS NULL OR plan IN ('free', 'pro', 'team'))` to enforce SQL-comment-documented enum at DB layer.
- `ops/rls_create_osm_reader.sql` — added `GRANT SELECT ON TABLE waitlist_emails TO osm_reader` (defensive: future admin viewer page reads without RLS silent-empty bug).

## [0.13.0] — 2026-05-28 — M10B P0: Quota gating + plan schema + usage dashboard (PR #200)

### Added

- `migrations/m13_006_plans.sql` — `plans` table (4 tiers: free-grandfathered/free/pro/team; `limits` JSONB with `rpm` + `monthly_quota`); `api_keys.plan_id` FK (DB-level DEFAULT `'free'` to prevent NOT NULL constraint violation on new INSERT post-migration); `usage_counter` table (`api_key_id`, `period_yyyymm`, `call_count`). ADR-0039 control-plane DDL. (PR #200)
- `migrations/m13_007_usage_counter_cascade.sql` — ON DELETE CASCADE on `usage_counter.api_key_id` FK; prevents cross-test contamination via SERIAL id reuse. (PR #200)
- Plan-aware MCP middleware (`src/mcp/middleware.py`) — per-plan RPM + monthly quota enforcement; `X-RateLimit-Limit` / `X-RateLimit-Remaining` / `X-RateLimit-Reset` + `X-Quota-Limit` / `X-Quota-Remaining` response headers; 429 differentiation (`rpm_exceeded` vs `monthly_quota_exceeded` reason codes). (PR #200)
- `GET /api/account/usage` endpoint (`src/web_ui/routes/account.py`) — returns current plan info + monthly quota counters for the authenticated user. (PR #200)
- `/account/usage` dashboard page (Astro + React island) — customer-facing live quota view reading `usage_counter` directly. (PR #200)
- `/account/*` gate with `?return=` round-trip redirect through `/admin/login` (CWE-601 path-only allowlist). (PR #200)
- Pricing UI synced to m13_006 seed values (Free 100 calls/30 rpm, Pro 10000/120, Team 100000/300, Grandfathered 1000/60); free-tier stale "5 MCP tool calls / day" claim removed from `site/src/pages/pricing.astro`. (PR #200)
- 5 principle-level operator runbooks under `docs/deploy/runbooks/` (RLS cutover, FERNET provision, post-PR OPS, backup+DR drill, prod smoke 24 tools). (PR #200)

### Fixed

- `ops/rls_create_osm_reader.sql` — portable across DB names via `psql -v db_name=$DB_NAME`; GRANT SELECT ON `plans` + GRANT SELECT, INSERT, UPDATE ON `usage_counter` to `osm_reader` role (required after RLS cutover). (PR #200 Wave 1 + post-review fix)
- `.github/workflows/nightly-smoke.yml` — drops `--local-path` flag (removed in PR #162); closes silent CI failures in #164/#167/#168/#178/#195/#198. (PR #200 Wave 1)
- `docs/deploy/pre-launch-checklist.md` — tool signature drift (`model_inspect`/`module_inspect`/`entity_lookup`); item #15 reference to 6 flat tools already removed in v0.6. (PR #200 Wave 1)
- `pg_pool.checkout()` context-manager migration — 6 sites in `src/mcp/middleware.py` corrected to use `PgPool` public API. (PR #200 post-review fix)
- ON DELETE CASCADE structural hardening (`m13_007`) + `try/finally` cleanup in `test_middleware_quota.py` + extended `_reset_mcp_middleware_state` autouse cache list. (PR #200)

---

## [Merged into v0.13.1] — Data completeness + resource RBAC + observability + backup (feat/osm-data-completeness-rbac)

> **Note:** This block was recorded as `[Unreleased]` before v0.13.1 was cut. All changes
> listed here are included in the `[0.13.1]` release above (shipped untagged — see release
> policy note at the top of this file).

7 tool output gaps (G1-G7) + timeout fix (T1) + resource RBAC hardening (R1/R2/R5) + Era1 comodel fix (C2) + Prometheus histogram (M10C) + Neo4j online backup (#13).
**Tool count stays 24** (no new tool signatures, no new params) — no odoo-mcp-client mirror PR needed.
No new Postgres migration. No reindex auto-triggered; OPS re-index/re-embed actions documented in runbook.

### Added

- **`src/metrics.py`** — Prometheus `embedder_batch_duration_seconds` histogram (M10C WI-D1). Registered at `GET /metrics` on MCP port `:8002` (public, no auth — mirrors `/health`; nginx must IP-restrict it — see deploy guide). Buckets: `(0.1, 0.25, 0.5, 1.0, 1.5, 2.5, 5.0, 10.0, 30.0, 60.0)` s. Per-sub-batch observation inside `Qwen3Embedder.embed()`. Cross-process caveat: only query-embed calls in MCP process are visible (batch indexer runs in a separate OS process). `prometheus_client>=0.20` added to `pyproject.toml`. **Relocated from `src/mcp/metrics.py` → `src/metrics.py`** (shared layer) per the code-review pipeline-import fix below.
- **`tests/test_metrics_endpoint.py`** — 9 unit + endpoint tests for Prometheus histogram.
- **`tests/test_resource_tenant_isolation.py`** — 17 parametrized tests for resource RBAC: model/field/method/module/view handlers return scoped data when tenant context is set; no cross-tenant content leak.
- **`tests/test_neo4j_online_backup_roundtrip.py`** — integration round-trip test (export + restore) using testcontainers Neo4j Community image. Marked `neo4j`.

### Changed

#### Tool output completeness (ADR-0023 hardening — G1-G7)

- **`impact_analysis`** — views/methods/super-methods capped at 20 (`LIST_PREVIEW_MAX_ITEMS`) with `├─`/`└─` tree connectors + `... and N more` disclosure. Dependent-modules capped at 30 (`IMPACT_MODULES_MAX`, new constant) with "run with `profile_name=<p>` to scope" hint. Risk score computed from full count (not capped). (`src/mcp/server.py` G1)
- **`find_examples` / `find_style_override`** — adds ANN disclosure line: "showing N of M semantic candidates — increase `limit`" when `limit < ANN_LIMIT`; "ANN capped at 20 candidates" when `limit >= ANN_LIMIT`. (`src/mcp/server.py` G2)
- **`find_deprecated_usage`** — overflow message shows "showing N of M+ hits" (lower-bound total) + kind-filter hint. No new `start_index` parameter (avoids client mirror; full pagination deferred). (`src/mcp/server.py` G3)
- **`_resolve_method` override chain** — capped at 20 with `├─`/`└─` connectors + `... and N more` disclosure + `entity_lookup(method='…')` escape-hatch hint. (`src/mcp/server.py` G4)
- **`odoo://stylesheet` resource** — truncated at `STYLESHEET_RESOURCE_MAX_BYTES = 131_072` (128 KB); `# [truncated at 128 KB — full file: {N} bytes]` prepended. (`src/mcp/resources.py` G5)
- **`describe_module`** — adds `Next: module_inspect(method='dependencies')` hint when depends list > 20 entries. (`src/mcp/server.py` G6)
- **`suggest_pattern`** — adds `odoo://{version}/pattern/{id}` URI escape-hatch in snippet footer. (`src/mcp/server.py` G7)

#### Timeout fix (T1)

- **`setup_indexes()`** — new `CREATE INDEX IF NOT EXISTS FOR (n:Method) ON (n.model, n.odoo_version)` — resolves partial-scan timeout on `model_inspect`/`module_inspect`/`describe_module` for models with 50+ extending modules (e.g. `sale.order`). OPS: admin must re-run `python -m src.cli index --setup-indexes` on prod to create the index on existing data. (`src/indexer/writer_neo4j.py` T1)

#### Resource RBAC hardening (R1/R2)

- **Resource cache key** — gains `::t{tenant_id}` suffix (Option A): admin key → `::t_admin`, tenant key → `::t{id}`. Prevents cross-tenant cache pollution ahead of private-tenant indexing. Pattern + stylesheet handlers exempt (already globally scoped or use `_scope_pred`). (`src/mcp/resources.py` R1)
- **`resources_index` scope filter** — `_fetch_top_models` and `_fetch_indexed_versions` now use `_scope_pred` — discovery URIs are tenant-scoped; avoids over-inclusive `resources/list` response. (`src/mcp/resources_index.py` R2)
- **Cross-process scope cache invalidation** — DEFERRED (R3): staleness bounded at 60s TTL; Redis/PG-NOTIFY deferred to M14+.

#### Era1 comodel fix (C2)

- **`parser_python.py` `_extract_columns_dict_fields()`** — now extracts `comodel_name` for Many2one/One2many/Many2many from AST-parseable v8/v9 files (positional arg or `comodel_name` kwarg). Previously only the text-regex fallback path did this. Fixes `resolve_orm_chain` on v8/v9 AST-path modules. 2 regression tests added. OPS: re-index v8/v9 `--full` required. (`src/indexer/parser_python.py` C2)

#### Neo4j online backup (ADR-0018 update — WI-D2)

- **`src/cli.py`** — `backup` command now exports Neo4j via Bolt driver streaming (`MATCH (n) RETURN …` → CREATE + MATCH/MERGE relationship statements). Bundle contains `neo4j.cypher` (text, online) instead of `neo4j.dump` (binary, offline). Neo4j stays running during backup. Zero new server-side deps (uses existing `neo4j` Python package; no APOC, no Enterprise). `restore` auto-detects `neo4j.cypher` vs legacy `neo4j.dump` (prints manual-restore note for old bundles). **A Neo4j restore failure now propagates a non-zero exit code** (see code-review fixes below — superseded the original non-fatal behaviour).
- **`docs/adr/0018-backup-contract.md`** — updated contract (neo4j.dump → neo4j.cypher), rationale, restore prerequisites, consequences. (`src/cli.py`, `docs/adr/0018-backup-contract.md`)

### Fixed (code review — PR #189)

- **DR safety in `restore` (`src/cli.py`, ADR-0018)** — three hardening fixes so a corrupt/partial Neo4j restore can no longer silently destroy the live graph:
  - `_restore_neo4j_cypher` now **validates the cypher file before the destructive `MATCH (n) DETACH DELETE n`**: ≥1 executable statement AND the export completeness trailer (`REMOVE n.__eid__`) must be present. An empty/truncated dump returns an error and the graph is never wiped.
  - `_restore_bundle` writes a **pre-restore Neo4j safety snapshot** (`pre-restore-<ts>-neo4j.cypher` via `_export_neo4j_online`) into `BACKUP_DIR` — parity with the existing Postgres safety backup. If the live graph is reachable but the snapshot fails, the restore aborts before wiping; if Neo4j is unreachable/unconfigured (so the restore cannot wipe anything either), the snapshot is skipped.
  - A **Neo4j restore failure now propagates a non-zero exit code** (Postgres success is still reported). Previously a failed/partial graph exited `0`, hiding the failure from DR automation.
- **Tree connector (`src/mcp/server.py`, ADR-0023 §1.2)** — the `_resolve_method` override-chain and `impact_analysis` (`_append_capped_section`) renderers now delegate connector assignment to `render_list_block`, so the `... and N more` disclosure row gets the `└─` connector as the last child (it was previously emitted without any connector).
- **Memory + snapshot consistency in `_export_neo4j_online` (`src/cli.py`)** — the export now **streams each statement straight to the file handle** instead of accumulating the whole graph in an in-memory list (ADR-0018 sizes the graph at ~1-2M nodes), and reads nodes + relationships inside **one explicit read transaction** so a concurrent indexer write cannot produce a dangling-relationship dump. Output format is byte-identical (round-trip test unchanged).
- **Pipeline import discipline** — `embedder_batch_duration_seconds` metric **relocated `src/mcp/metrics.py` → `src/metrics.py`** so `src/indexer/embedder.py` no longer imports the server (`src.mcp`) layer (one-way pipeline rule, CLAUDE.md). New `tests/test_pipeline_import_discipline.py` guards the rule via static AST analysis.
- **Deterministic ORDER BY in `resources_index._fetch_top_models` (`src/mcp/resources_index.py`)** — added `mod.name ASC` tiebreak so the discovery index order is stable when one model name is defined by several modules at the same `dep_count` (Neo4j 5.x gotcha).
- **Observability invariant doc (`src/indexer/embedder.py`, ADR-0010 D7)** — corrected the comment + ADR that claimed `_hist.observe` and `call_count += 1` are co-located in the same critical section. They are co-located only on the single-batch path; on the multi-batch path `observe()` runs per sub-batch (correct latency granularity) and `call_count += 1` once per `embed()` call. No metric-semantics change.
- **`/metrics` nginx hardening (docs-only)** — `docs/deploy.md` + `docs/deploy/nginx-m8.conf` now document and template an IP-restricted `location = /metrics` (allow scraper IP / `deny all`), since `/metrics` bypasses app-layer auth (standard Prometheus pattern; mitigation at the proxy).
- **Tests** — `tests/test_cli_restore_bundle.py` extended (empty/truncated-dump refuse-to-wipe; safety-snapshot-failure aborts; Neo4j-failure non-zero exit; single-transaction + streaming export contract); `tests/test_tree_disclosure_connector.py` (disclosure-row `└─` contract); `tests/test_pipeline_import_discipline.py` (indexer ✗→ mcp).

### OPS — admin actions required on production (code done, not yet run)

See `docs/deploy/reindex-v8-v19-runbook.md §Post-PR Wave (feat/osm-data-completeness-rbac)` for the full checklist. Summary:

1. **Re-run `setup_indexes()`** — creates `Method(model, odoo_version)` index (T1 timeout fix).
2. **Re-index v8/v9 `--full`** — materializes `comodel_name` on Field nodes (Era1 C2 fix).
3. **Re-embed v9.0** — `find_examples` v9 returns empty; suspected partial re-embed on prod.
4. **M13 close OPS (pre-existing):** `ops/cleanup_absolute_path_nodes.cypher`, RLS FORCE cutover (`osm_reader` role + DSN split), FERNET credstore cut — see runbook §5.14.

---

## [Merged into v0.13.1] — Web-UI multi-tenant RBAC + self-service portal (W0-W4)

> **Note:** This block was recorded as `[Unreleased]` before v0.13.1 was cut. All changes
> listed here are included in the `[0.13.1]` release above (shipped untagged — see release
> policy note at the top of this file).

Batch 5 PRs (#174/#177/#179/#180/#181). **DOCS-ONLY wave này (W5).** Tool count stays **24**. Một Postgres migration mới (`m13_005_tenant_members.sql`) — admin phải chạy `python -m src.db.migrate` trước khi deploy. Không cần reindex.

### Fixed — sync-tool context propagation: ContextVar replaces threading.local() (fix/sync-tool-context-propagation, #197)

- **Bug:** `set_active_version` / `set_active_profile` crashed on the live server with
  `invalid literal for int() with base 10: 'default'`. Root cause is a **coroutine race**, not a
  worker-thread issue: asyncio multiplexes all concurrent requests on a single event-loop thread, so
  the `threading.local()` (`_api_key_id_local` / `_tenant_id_local`) populated by `UsageLogMiddleware`
  was **shared** across coroutines — one request's `finally` (`del .value`) wiped the value mid-flight
  of another, so the sync tool body read the `'default'` sentinel → `int('default')`. FastMCP 2.14.7
  runs sync `@mcp.tool` bodies inline on the event-loop thread (no `anyio.to_thread`), so a single
  sequential request never crashed — only concurrent prod traffic + fire-and-forget log/audit tasks
  triggered it.
- **Fix:** `src/mcp/server.py` — `_api_key_id_var` / `_tenant_id_var` are now `contextvars.ContextVar`
  (each coroutine gets its own copy; also propagates into `anyio.to_thread` if FastMCP ever offloads
  sync tools). `src/mcp/tool_log_middleware.py` — `_set_server_*` return tokens; `on_call_tool` /
  `on_read_resource` use token-reset in `finally`. `src/mcp/session.py` — belt-and-suspenders: a
  non-numeric `api_key_id` (the `'default'` sentinel / stdio transport) now skips the DB op instead of
  raising.
- **Blast radius:** `_tenant_id_var` had the same race; it feeds RLS/tenant scoping. The fix closes a
  latent fail-OPEN window (a tenant request whose `tenant_id` got wiped → `None` → unrestricted). With
  the ContextVar fix each coroutine's tenant_id is isolated. `tenant_id=None` remains "global/admin key
  by design", never "lost → leak". Pre-existing (session/middleware last touched by #171/#162/#155, not
  the #191–196 cleanup wave).
- **Tests:** `tests/test_context_propagation.py` — ContextVar isolation under `asyncio.gather`; a
  deterministic (`asyncio.Event`) reproduction of the historical `threading.local` wipe; an
  **end-to-end** test driving a real sync `@mcp.tool` through the real `UsageLogMiddleware` via an
  in-memory `fastmcp.Client` (asserts the tool body sees the authenticated context, not `'default'`);
  session non-numeric guards. 5 existing test files migrated to the `_var.set()/.reset(token)` API.

### Fixed — M13 heal stale unresolved flags on already-resolved nodes/edges (fix/m13-heal-resolved-unresolved-flags)

- **`ops/cleanup_resolved_unresolved_flags.cypher`** (new) — one-time prod heal for the "Residual 2"
  scenario: 153 View/QWebTmpl nodes (`module<>'__unresolved__'`, `unresolved=true`) and 326 incident
  edges (`unresolved=true`) that survived the previous `ops/cleanup_unresolved_placeholders.cypher`
  because those nodes had already had their `module` rewritten to a real value by an old write pass,
  so the placeholder-deletion script (which targets `module='__unresolved__'`) left them intact.
  The heal script only SETs `unresolved=false`; it does NOT delete any nodes or edges.  Idempotent.
  Run: `docker compose exec -T neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" -f /dev/stdin < ops/cleanup_resolved_unresolved_flags.cypher`
  Expected: `nodes_healed ≈ 153`, `edges_healed ≈ 326`; zero on rerun.
- **`src/indexer/writer_neo4j.py::Neo4jWriter.heal_resolved_unresolved_flags`** (new method) —
  defense-in-depth heal called automatically at the end of `gc_unresolved_placeholders`.  Clears
  `unresolved=true` on any `View`/`QWebTmpl` node whose `module <> '__unresolved__'` (real by
  definition) and on any edge whose target is a real node, scoped by `odoo_version`.  Future
  stragglers heal automatically at the next `--gc` run without operator action.
- **`docs/adr/0007-incremental-indexer.md` §D5** — documented Residual-2 scenario, correctness
  argument, and new method in implementation references.
- **`tests/test_gc_unresolved_placeholders.py`** (6 new tests in `TestHealResolvedUnresolvedFlags`)
  — View node+edge healed; QWebTmpl node+edge healed; genuine placeholder preserved (not
  false-healed into a phantom real node); version scoping; idempotent; gc wires heal automatically.

### Fixed — M13 index hygiene (feat/m13-cleanup-automation, #194)

- **`ops/cleanup_test_sentinel_modules.cypher`** (new) — removes 2 test-sentinel Module nodes
  (`lt_globex_only` v97.0 + `lt_globex_only2` v96.0) that leaked into prod Neo4j from a test
  run against the live DB.  Nodes have `path=NULL`, `repo_id=NULL`, 0 edges; inert but pollute
  raw Neo4j version queries.  Scoped by exact `(name, odoo_version)` pair; idempotent.
- **`src/indexer/incremental.py` docstring fix** — `filter_modules_by_changed` docstring
  incorrectly claimed `ModuleInfo.path` is "typically relative".  Corrected: `ModuleInfo.path`
  holds the ABSOLUTE module directory (`str(module_dir)`, `registry.py:266`); `pipeline.py:312`
  converts `git diff` relative paths to absolute before passing them to `filter_modules_by_changed`
  so the equality is absolute-vs-absolute and correct.  No logic change.
- **`src/indexer/writer_neo4j.py` — View / QWebTmpl placeholder MERGE key fix** — placeholder
  nodes for unresolved `INHERITS_VIEW` / `EXTENDS_TMPL` targets previously used a 3-property
  MERGE key `{xmlid, module:'__unresolved__', odoo_version}` while the real node uses 2-property
  `{xmlid, odoo_version}`.  Key divergence produced 54 "shadow" View pairs on prod (one real +
  one placeholder for the same `xmlid+version`).  Fix: placeholder MERGE now uses the same 2-key
  so it converges on the real node when it already exists; `ON CREATE` stamps `unresolved=true` +
  `module='__unresolved__'` only for genuinely new placeholders.  No schema migration; no reindex.
- **`src/indexer/writer_neo4j.py` — View / QWebTmpl `unresolved` flag cleared on real write**
  (residual gap from MERGE-key fix above) — after key convergence, a real View/QWebTmpl write
  lands on the same node as the placeholder (no shadow), but the real SET block did not clear
  `unresolved=true`.  The converged node ended up `module=<real>, unresolved=true`, causing
  node-level filters in `server.py` (~l.986, ~l.977, ~l.722, ~l.1421, ~l.3986) to wrongly hide
  the view even though its module was already resolved.  Fix: real View and QWebTmpl SET blocks
  now unconditionally write `v.unresolved = false` / `t.unresolved = false` (a node appearing in
  `result.views`/`result.qweb` IS real/resolved by definition).  Model and OWLComp are NOT
  affected: their MERGE key includes `module` (`{name, module, odoo_version}`), so a real write
  never lands on a placeholder — their placeholder (`module='__unresolved__'`) and real
  (`module=<real>`) are always distinct nodes.  Edge-staleness one-liner also applied: resolved
  `INHERITS_VIEW` and `EXTENDS_TMPL` MERGEs now include `ON MATCH SET r.unresolved = false` so
  an old `{unresolved:true}` edge from the placeholder phase is cleared the next time the child
  is re-indexed (rather than waiting for a `--gc` run).
- **`src/indexer/writer_neo4j.py::gc_unresolved_placeholders`** (new method) — DETACH DELETEs
  all `{unresolved:true, module:'__unresolved__'}` placeholder nodes scoped by `odoo_version`.
  MCP server already filters these at read time (30+ `module <> '__unresolved__'` sites); safe to
  remove.  Called automatically when `--gc` is requested (alongside existing `gc_stale_modules`).
- **`ops/cleanup_unresolved_placeholders.cypher`** (new) — one-time ops script for existing prod
  graph (2,068 placeholder nodes / ~5,404 `{unresolved:true}` edges / 54 View shadow pairs).
  Run before or after deploying this PR; `--gc` handles future accumulation.
- **`docs/adr/0007-incremental-indexer.md` §D5** — updated to document M13 placeholder GC
  extension and View MERGE-key fix.
- **`tests/test_gc_unresolved_placeholders.py`** (9 tests, 2 new for the `unresolved` flag gap) —
  regression: no shadow View after writer fix; `unresolved` flag cleared after real write for both
  View and QWebTmpl; gc removes placeholders; gc preserves real nodes; gc is idempotent; gc is
  version-scoped.  All pass.

### Added — WI-7 FERNET credstore cut (feat/wi7-fernet-credstore-cut)

- **[WI-7] FERNET key delivered via systemd credential store (webui+backup `LoadCredential`,
  CLI via `osm-fernet-run`); removed from `.env`/`webui.env`. RLS enforcement still pending.**
  - `docs/deploy/odoo-semantic-webui.service` — `LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY`
    now active (replaces the commented-out line from #185). Key lives root:root 0600 at
    `/etc/credstore/FERNET_KEY`; PREREQUISITE: provision before enabling the unit
    (missing source = 243/CREDENTIALS hard-fail, NOT a soft fallback).
  - `docs/deploy/odoo-semantic-backup.service` — same `LoadCredential=` added so the opt-in
    `--bundle-passphrase-env` DR bundle (`fernet.enc`, ADR-0018) sources `FERNET_KEY` from
    credstore. The nightly bundle (`postgres.sql` + `neo4j.dump` + `manifest.json`) contains
    no `fernet.enc` and does not read FERNET (the credstore source must still exist, else the
    unit hard-fails 243/CREDENTIALS at startup).
  - `docs/deploy/osm-fernet-run` (new, mode 0755) — `systemd-run -p LoadCredential=` wrapper
    for ad-hoc CLI (indexer/rotate-fernet/restore); closes the CLI delivery gap; must run as root.
  - `docs/adr/0020-fernet-key-delivery.md` — §5 and §6 updated: holistic cut realized;
    "zero net hardening / commented out" caveat resolved; 243/CREDENTIALS hard-fail warning retained;
    `$FERNET_KEY` env fallback for dev/non-systemd preserved.
  - `docs/deploy.md §12` Option B — updated to final design: provision credstore with EXISTING
    key, strict ordering, CLI via wrapper, 24.04+26.04 compatibility.
  - `docs/deploy/install-runbook.md` — REQUIRED credstore-provision step added before
    `systemctl enable --now` of webui/backup units.
  - `docs/deploy/reindex-v8-v19-runbook.md §FERNET cutover` — updated from "commented out /
    provision before uncommenting" to "LoadCredential now active; provision credstore as prerequisite".
  - `docs/deploy/backup-runbook.md` — FERNET delivery section added; ad-hoc CLI via `osm-fernet-run`.
  - `TASKS.md WI-7` — FERNET credstore sub-items marked `[x]` DONE; RLS sub-items remain `[ ]` pending.
  - Prod unaffected until the /tmp ops scripts (credstore provision + restart sequence) run.
  - RLS enforcement (`osm_reader`, `FORCE ROW LEVEL SECURITY`, DSN switch) explicitly OUT of
    scope for this PR — separate effort requiring prior code changes.

### Fixed — webui unit LoadCredential decoupled (#185)

- **`docs/deploy/odoo-semantic-webui.service`** — commented out
  `LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY` (was added in #173, caused
  status=243/CREDENTIALS on prod where `/etc/credstore/FERNET_KEY` does not yet exist).
  Root cause: systemd `LoadCredential` with a missing source is a **hard fail**, not a
  soft fallback to `EnvironmentFile=`. Additionally, `src/cli.py` (indexer +
  `rotate-fernet`) reads FERNET_KEY from env/`.env` only (no credential access), so
  a webui-only LoadCredential provides zero net hardening while risking a boot failure.
  The holistic WI-7 OPS cut (credstore + CLI coverage + `.env` removal) is the correct
  path; env delivery is the uniform source until then. No code change; unit template + docs only.

### W0 (#174) — Admin gate + SIGNUP_ENABLED

#### Added
- **`SIGNUP_ENABLED` config flag** (`src/web_ui/config.py`) — default `False` (invite-only). Đọc từ env var `SIGNUP_ENABLED=1` hoặc INI `[webui] signup_enabled = true`. Khi `False`, `POST /api/auth/register` và OAuth new-account path trả 403. Xem `docs/deploy.md §Auth - SIGNUP_ENABLED`.
- **`Depends(require_admin)` áp lên 19 route mutating** — repos, ssh_keys, operations, jobs. Route `restore` giữ `require_admin_with_fresh_mfa`. Self-service routes (api_keys/totp/feedback) giữ ownership-scope.

### W1 (#177) — Tenant membership + admin tenant CRUD (ADR-0038)

#### Added (migration required)
- **`migrations/m13_005_tenant_members.sql`** — 3-part migration:
  - `tenant_members(user_id, tenant_id, role, created_at)` M:N join table; `PRIMARY KEY (user_id, tenant_id)`.
  - `ALTER TABLE webui_users ALTER COLUMN password_hash DROP NOT NULL` — đóng issue #176 (OAuth-only users đã INSERT NULL trên prod).
  - `CHECK (profiles.name NOT LIKE '%,%')` — GUC-delimiter guard ngăn profile name chứa dấu phẩy, bảo vệ RLS `string_to_array` (ADR-0034 A4).
- **`resolve_tenant_scope_web(request)` / `ALL_TENANTS` / `is_in_scope`** trong `src/web_ui/auth.py` — write-side scope helper (admin = `ALL_TENANTS` sentinel; non-admin = set of tenant_id from `tenant_members`).
- **`routes/tenants.py`** — admin-only tenant/member/resource CRUD: `GET/POST /api/tenants`, `DELETE /api/tenants/{id}` (409 nếu còn resources), `GET/POST/DELETE /api/tenants/{id}/members`.
- **Astro page `/admin/tenants`** — quản lý tenant + thành viên (admin-only).
- **Membership model (b)** — user đa-tenant (consultant/agency persona). Active-tenant = **Option A** (explicit `tenant_id` trong request body, stateless, auditable).

#### Notes
- `#175` (audit coverage) đã FOLD vào W3; `#176` (password_hash nullable) đã FOLD vào W1 m13_005. Cả hai CLOSED.
- ADR-0038 `docs/adr/0038-tenant-rbac-web-ui-write-side.md` committed.

### W2 (#179) — Customer self-service portal

#### Added
- **`tenant_write_allowed(scope, tenant_id)`** trong `src/web_ui/auth.py` — write-side guard STRICTER than `is_in_scope`: `tenant_id IS NULL` (shared) → admin-only write; non-admin chỉ write vào tenant của mình.
- **`GET /api/repos/profiles` tenant-filtered** — non-admin chỉ thấy profile trong scope (`is_in_scope`) + shared; `tenant_id` field có trong mỗi profile/repo response.
- **4 route repo mở cho non-admin với tenant scope:**
  - `POST /api/repos/repos` — thêm repo vào tenant-owned profile
  - `PATCH /api/repos/repos/{id}` — cập nhật repo metadata trong scope
  - `DELETE /api/repos/repos/{id}` — xóa repo trong scope
  - `POST /api/repos/repos/{id}/index` — trigger index cho repo trong scope
- **`GET /api/account/tenants`** (`routes/account.py`) — trả danh sách tenant của session user kèm `role` (portal header).
- **Astro page `/account/repos`** — customer self-service repo management.

#### Notes (ADR-0038 D9-D13)
- Admin-only routes (profile CRUD, bulk ops, tenant CRUD, SSH keys, operations) KHÔNG thay đổi từ W0/W1.
- **SSH key cho non-admin (ADR-0038 D13):** non-admin quản lý repo SSH KHÔNG chọn key — server resolve key access dùng chung (`key_type='access_key'`, lấy row đầu theo id); client-supplied `ssh_key_id` của non-admin bị bỏ qua. Áp dụng cho **cả `POST add_repo` lẫn `PATCH update_repo`**: trên PATCH, `ssh_key_id`/`clear_ssh_key` của non-admin bị bỏ qua (giữ nguyên key hiện có; chỉ resolve shared key khi URL chuyển sang SSH mà repo chưa có key) — đóng lỗ chọn key chéo-tenant trên đường PATCH (code review PR #183). Admin vẫn chọn key từ dropdown trên cả hai route. Portal `/account/repos` hiển thị hướng dẫn: user tự thêm public key (admin công bố) vào git host của mình.

### W3 (#180) — Diagnostics + admin user creation + audit coverage

#### Added
- **`GET /api/operations/diagnose`** — delegate sang `src/diagnostics.py` (SSOT dùng chung với CLI `diagnose` subcommand). Trả trạng thái Postgres, Neo4j, Ollama, FERNET_KEY, config.
- **`src/diagnostics.py`** — module SSOT, tách khỏi `cli.py`.
- **`POST /api/admin/users`** (`routes/admin_users.py`) — admin tạo user mới với temp-pass hoặc invite link (one-time).
- **`GET /api/admin/audit-log`** — paginated + filterable audit log viewer (admin-only).
- **Trang `/admin/audit-log`** (Astro SSR).
- **`@audit_action` mở rộng** — bổ sung cho: `operations.index_all`, `jobs.reset`, `user.deactivate`, `user.reactivate`, `user.reset_password_link` (5 action mới).
- **Regression guard `enumerate-app`** — test kiểm tra mọi route mutating (HTTP method != GET) gắn với admin phải có `__audit_action__` marker; fail khi thêm route mới mà quên audit.

#### Changed
- ADR-0021 taxonomy cập nhật với 5 action mới.
- **BREAKING (CLI `osm diagnose --json`):** schema thống nhất theo SSOT `src/diagnostics.py` — mỗi check đổi key `"check"` → `"name"` và trạng thái lỗi `"status": "fail"` → `"status": "error"` (giá trị hợp lệ nay là `ok`/`error`/`skipped`), kèm trường `"overall": "ok"|"degraded"`. HTTP `GET /api/operations/diagnose` dùng cùng schema. Pipeline cron/alert nào parse output `--json` cũ (`check`/`fail`) cần cập nhật key.

### W4 (#181) — Data-driven version list + worker controls

#### Added
- **`GET /api/versions`** (`routes/versions.py`) — đọc `src/indexer/spec_data/bootstrap_versions.json` (12 phiên bản v8-v19), sort numeric, trả `{"versions": ["8.0", ..., "19.0"]}`. Dùng cho các dropdown version trong Admin UI.
- **3 dropdown version trong Admin UI** — index-core, seed-patterns (thêm option 'all'), add-repo (populate từ `GET /api/versions`).
- **Worker controls trong index-all:** `profile_workers` (1-4, parallel profiles) + `max_workers` (1-8, parallel repos per profile) + `--gc` flag (cleanup stale Module nodes).
- **Branch hint** trong form add-repo — chọn version ở dropdown tự pre-fill ô branch input (ví dụ chọn `17.0` → branch input điền sẵn `17.0`); user vẫn sửa được.

---

## [Merged into v0.11.0] — WI-7 FERNET hardening + RLS armed-but-dormant + Path portability (ADR-0037)

> **Note:** This block was recorded as `[Unreleased]` before v0.11.0 was cut. All changes
> listed here are included in the `[0.11.0]` release below (shipped untagged — see release
> policy note at the top of this file).

### WI-7 — FERNET secrets hardening (M13)

**Security / breaking change.** No reindex required.

#### Changed
- **Central FERNET key getter (`src/crypto.py`)** — new `get_fernet_key()` /
  `get_fernet()` with two-source resolution: `$CREDENTIALS_DIRECTORY/FERNET_KEY`
  (systemd `LoadCredential`, preferred) → `$FERNET_KEY` env var (backward-compatible
  fallback). All five call sites refactored to use the central getter.
- **`rotate-fernet` now covers `totp_secrets`** — `totp_secrets.secret_encrypted`
  is re-encrypted in the same atomic transaction as `ssh_key_pairs.private_key_encrypted`.
  `row_count` in `key_rotation_log` = ssh_rows + totp_rows. If any row in either
  table fails to decrypt → rollback all.

#### Removed (breaking)
- **`--old-key` / `--new-key` CLI flags** removed from `rotate-fernet` sub-command.
  These flags were deprecated in M9 (ADR-0020 F13) and promised removal in M10.
  **Migration:** use `--old-key-env OLD_FERNET_KEY --new-key-env NEW_FERNET_KEY`
  (already the default) or set env vars directly.

#### Docs
- ADR-0020 updated: WI-7 findings, central getter, LoadCredential delivery,
  extended rotation atomicity, Consequences section.
- `docs/deploy.md` §12: LoadCredential OPS cutover steps + rotation flow update.

### WI-7 — RLS policy armed-but-dormant (M13, migration m13_004)

**Security / defense-in-depth.** No reindex required. Tool count stays **24**.

#### Added
- **`migrations/m13_004_embeddings_rls.sql`** — `ALTER TABLE embeddings ENABLE ROW LEVEL SECURITY`
  + `CREATE POLICY embeddings_tenant` dùng GUC `app.allowed_profiles` (sentinels: `'*'` = admin,
  `IS NULL` = shared, `= ANY(string_to_array(...))` = tenant). Policy wired vào read path MCP tier
  qua `SET LOCAL app.allowed_profiles` per request (code trong `src/mcp/server.py`).
- **`docs/deploy/odoo-semantic-webui.service`** — `LoadCredential=FERNET_KEY:/etc/credstore/FERNET_KEY`
  initially added (#173), then **commented out** (#185): a missing `/etc/credstore/FERNET_KEY`
  hard-fails the unit at status=243/CREDENTIALS (NOT a soft fallback); `src/cli.py` (indexer +
  `rotate-fernet`) also needs FERNET_KEY via env and has no systemd credential access — env
  delivery is the uniform source for all consumers until WI-7 holistic OPS cut. The shipped
  template uses `EnvironmentFile=` only; LoadCredential will be uncommented at cut time.

#### Behaviour note
Migration này là **no-op trên production cho đến khi OPS chạy runbook §5.14**: app connect
bằng owner role (`odoo_semantic`), `ENABLE` không `FORCE` = owner bypass = policy không có
hiệu lực. Read-guard thực sự vẫn là SQL `AND profile_name = ANY(%s)` (WI-4, shipped v0.10.0).
`FORCE ROW LEVEL SECURITY` + non-owner read role `osm_reader` + tách read-DSN của MCP tier
là các bước OPS thủ công (reindex runbook §5.14), KHÔNG chạy tự động.

#### Docs
- ADR-0034 Amendment A4: giải thích partial landing, known-constraint GUC delimiter,
  quan hệ với A2.
- Reindex runbook §5.14: hướng dẫn FORCE + role + DSN-split + verify + rollback.
- `m13_001` comment cập nhật: trỏ đúng sang m13_004 thay vì "deferred to a later migration".

---

Single PR. File paths are now **repo-relative everywhere** instead of server-absolute,
so an AI client on a different machine can map them onto its own checkout, and moving
the server to a new host no longer requires a reindex. Tool surface stays **24**.
Requires a full reindex v8→v19 after deploy + post-reindex cleanup (see below).

### Changed
- **Stored paths are repo-relative** (`addons/sale/models/sale_order.py`), not absolute.
  `repos.local_path` is the single absolute anchor. Relativization happens at the writer
  boundary via a transient `ModuleInfo.repo_root` (set in `build_registry`): `Module.path`,
  `OWLComp/JSPatch.file_path`, `Stylesheet.file_path` + `@import` targets (writer_neo4j),
  and `embeddings.file_path` for method/field/view/qweb/js + css/scss/less (writer_pgvector).
- **CoreSymbol / CLICommand** relativize against the Odoo source root in their parser
  (`odoo/orm/models.py`, `odoo/cli/server.py`) — they have no `repos` anchor.
- **8 MCP render sites** emit repo-relative paths via the new `_portable_path()` helper
  (find_examples, lookup_core_api, describe_module, module_inspect JS, resolve_stylesheet,
  find_style_override, + import/override chains). Idempotent → permanent safety-net for
  any legacy absolute row even before the reindex lands.
- **Repo identity is the portable git URL, not the server dirname.** Every `[repo]` label
  and the `describe_module` repo line now show `repo_url` (e.g. `github.com/odoo/odoo`)
  instead of the host checkout dirname (`odoo_17.0`) — the dirname is server-detail an AI
  client can't use. Neo4j-sourced tools coalesce `repo_url`→`repo` in-query (zero render
  edits); `find_examples` resolves `repo_id`→url at render (cached); dirname remains a
  fallback only when no URL is known. (PR review — AI-client lens.)
- **Server migration is now a `local_path` re-point, no reindex**: the `odoo://stylesheet`
  resource reconstructs the absolute on-disk path dynamically from `repos.local_path`
  (`resources.py`), and the DR runbook documents the re-point + cache-clear procedure.

### Fixed
- **Provenance gap**: css/scss/less embedding chunks now carry `repo` + `repo_id`
  (previously only `module` + `odoo_version`), so dropping the absolute path loses no
  identifying information.
- **GC alignment**: `live_paths` is relativized to match the relative `Module.path` —
  prevents the catastrophic case where every module looks stale and gets deleted.

### Ops
- Full reindex v8→v19 required. **After** it completes, run
  `ops/cleanup_absolute_path_nodes.cypher` to drop stale absolute-keyed Stylesheet /
  LintViolation nodes (their `file_path` is a MERGE-key component). Verify Neo4j +
  `embeddings WHERE file_path LIKE '/%'` are 0. See reindex runbook §3b.

### Docs
- ADR-0037 (path portability); reindex runbook §3b; disaster-recovery §Migration to New Host.

## [0.11.1] — 2026-05-23 — Pre-LIVE hygiene (read-side; no reindex)

Small follow-up after #165 (v0.11.0). **Read-side only** — no parser/writer change, no
new migration, **no reindex required**. Tool surface stays **24**.

### Removed
- **`scripts/cleanup_v96.cypher` + `tests/test_no_v96_data.py`** (stale one-shot relics).
  The script was an unguarded, label-blind `DETACH DELETE n WHERE n.odoo_version='96.0'`
  with zero operational wiring; `96.0` is now an active test-sentinel version (the 94-99
  band, alongside `TEST_VERSION=99.0`), so the guard test was a false-positive generator
  (it asserted 0 nodes at `96.0` on a DB where sibling tests legitimately seed `96.0`).
  The runbook §1a `snap_mod`-scoped cleanup (name+version pinned) supersedes the script,
  and the mandatory full reindex v8→v19 rebuilds the graph regardless.

### Documented (no behaviour change)
- **R-1 — `describe_module` depends-list intentionally unscoped** (ADR-0034 T7): code
  comments at `_describe_module` + `_describe_module_structured` explain why the manifest
  depends list returns names with no `_scope_pred("d")` — the asymmetry with the
  content-returning `_module_dep_closure` is by design (the list returns only names from
  the caller's own scoped manifest; the closure returns `dep.repo`/`repo_url` and so must
  filter). Confirmed not-a-leak; documented to prevent re-flagging.
- **Public-share semantics + future direction** (ADR-0034 T6): the binary
  `tenant_id IS NULL` = shared model is the launch design; re-classification is a
  read-side `tenant_id` flip (no reindex); per-repo / per-tenant publishing is a deferred
  product feature, **not** a gate for going multi-tenant LIVE. Runbook §5.12c cross-refs.
- **MED-3 — cross-tenant over-eager re-index** (reindex runbook Known Constraints):
  `find_dependent_repos` + basename-collision can NULL another tenant's `head_sha`
  (integrity/cost, **not** a confidentiality leak); accepted at current scale, revisit
  before scaling tenant count (ADR-0007 W14, ADR-0034 A3).

## [0.11.0] — 2026-05-23 — Parser correctness v8-v19, arch_snippet, tenant isolation, query/render, enrichment (WG-1..WG-5)

Six work-groups landed on `feat/osm-final-stretch` via the fix-wave integration branch.
Tool surface stays **24**. No new Postgres migrations. Requires a full reindex v8→v19
after deploy (see runbook §5.11-5.12 for the new pre-traffic multi-tenant gate).

### Added / Fixed — WG-1: Python parser correctness (v8-v19)
- **v9 Py2-syntax fallback**: `ast.parse` failure on Python-2-only tokens (`<>`, etc.)
  now falls back to `_parse_era1_text()` regex for both `_columns` AND `fields.X` new-API
  fields — prevents `account.py` losing 82 fields on v9 reindex.
- **`Many2oneReference` + `PropertiesDefinition` + `property` field types**: added to
  `FIELD_TYPES` (v13+ `Many2oneReference`; v16+ `PropertiesDefinition`;
  v8/v9 legacy `fields.property`). Previously caused silent Field node drops.
- **F-14 Selection positional guard**: `fields.Selection('_compute_sel')` positional
  string no longer stored as `string=` label.

### Added / Fixed — WG-2: JS parser + query.py path + NewId (v8-v19)
- **OWLComp dual-dispatch (JS-G1)**: `parser_js.py` era2 files for major>=14 now also
  call `_extract_era3_components()` — fixes 0 OWLComp for v14 (96 files), v15 (41), v16 (18).
- **JSPatch member-expr (JS-G2)**: `MyClass.patch("key", fn)` pattern now matched for
  major>=14 era2 extractor — fixes 0 JSPatch for v14-v16.
- **`odoo/osv/query.py` version-aware path (CORE-Q)**: `_resolve_core_paths` maps
  `odoo/tools/query.py` logical path to `openerp/osv/query.py` (v8/v9) or
  `odoo/osv/query.py` (v10-v15) — `class Query` now indexed for all 8 versions.
- **NewId `_V19_CURATED_FILES` entry (V19-G5)**: `odoo/orm/identifiers.py` added so
  `api_version_diff("NewId", 18, 19)` returns moved-not-removed.

### Added / Fixed — WG-3w: writer schema correctness (F-5, F-13, F-8, F-12, arch_snippet, V16-G2)
- **arch_snippet on View nodes**: ~20-30 line excerpt of `<arch>` stored at index time;
  surfaces in `resolve_view` and `model_inspect` output so agents see base view structure.
- **F-5 XML comment-led arch**: `parser_xml.py` skips comment nodes when detecting
  `view_type` from first child — prevents 'form' fallback on comment-led `<arch>`.
- **F-13 USES_FIELD module scoping**: MATCH key includes `module` — eliminates fan-out
  where one `self.X` ref matched Field nodes in every module with that field name.
  Known limitation: cross-module USES_FIELD edges are not generated (same-module-only
  is a precision-over-recall trade-off; see ADR-0034 T5).
- **F-8 USES_FIELD/DEPENDS_ON_FIELD batched tx**: UNWIND batch per method eliminates N+1
  transactions at reindex.
- **F-12 Module MERGE ON MATCH coalesce**: `coalesce($repo_url, m.repo_url)` prevents
  a second-pass write of `repo_url=None` overwriting existing value in multi-repo pool.
- **V16-G2 JSPatch entity_name**: chunk `entity_name` uses patch target class, not
  patch name key, for better semantic search quality.

### Added / Fixed — WG-3t: multi-tenant choke-point (13 leak sites, RELEASE GATE)
- **13 confirmed leak sites closed** (`server.py` + `orm.py` + resources.py) via
  the `_scope` helper + uniform `($allowed IS NULL OR all(...))` guard fragment;
  `profile_name` narrowing is now non-escalating and applied consistently to both
  Neo4j and pgvector paths (eliminates split-brain — see ADR-0034 T2).
- **`tests/test_cross_tenant_isolation.py`** extended to cover all 13 paths (style
  override/resolve, lint xml, api_version_diff, set_active_version probe,
  validate_relation, resolve_view parent, structured variant). Gate must be red when
  any site leaks.

### Added / Fixed — WG-4: query/render correctness
- **F-4 load order** (`_module_dep_closure`): `ORDER BY min_depth DESC` (deepest =
  highest depth number = install first); comment corrected.
- **`<list>` vs `<tree>` view type** (v18+ rename): queries filter
  `v.type IN ['tree','list']` and normalize for render — fixes 0 v18 list views
  returned by `model_inspect` / `find_override_point`.
- **file:line breadcrumb**: `line_start` / `file_path` projected in `find_examples`
  and `model_inspect` render — agents now see source location without a separate lookup.

### Added / Fixed — WG-5: cheap enrichment
- **Edition derive**: `Module.license` → `edition` tag (`CE` / `Odoo EE` /
  `Viindoo EE`) surfaced in `check_module_exists` and `model_inspect` output.
- **Module.summary / description** surfaced in `describe_module` output.
- **OWL field-widget pattern** (`fieldRegistry.add`) added to `patterns.json`.

### Changed — docs / data (this PR, WG-6)
- **`bootstrap_versions.json`**: corrected Bootstrap version + preprocessor for all
  12 versions (v8-v19). Key corrections: v8 BS 3.2.0 (was `3.x`); v9-v11 BS 3.3.5 +
  LESS (v11 was wrong BS-major "4" + SCSS); v12 BS 4.1.3 (was `4.1`); v14 BS 4.3.1
  (was `4.4`); v15 BS 4.3.1 NOT 5 (was `5.1`); v16 BS 5.1.3 (was `5.1`);
  v18/v19 BS 5.3.3 (was `5.3`). `preprocessor` field added; LESS entry-point paths
  corrected for v8-v11. Evidence: source-verified per v*-ground-truth.md S10.
- **ADR-0034**: tenant model clarification amendment (T1-T5) — shared vs own profiles,
  choke-point invariant, cross-process cache 60s constraint, `profile=[]` pre-reindex
  gate, USES_FIELD same-module-only known limitation.
- **ADR-0005**: v10 `__openerp__.py`-only known-miss documented (3 modules:
  l10n_fr_sale_closing, account_cash_basis_base_account, l10n_fr_pos_cert) — Keep
  Simple decision; DualManifestFinder deferred.
- **Reindex runbook**: new §5.11 (multi-tenant pre-traffic gate: profile=[], edition,
  OWLComp/JSPatch v14-v16, Query CoreSymbol, NewId, arch_snippet, cross-tenant leak
  test) + §5.12 (tenant API key ops); 12 new checklist rows.

### Notes
- v18 status: indexer-ready (parser, schema, tools all handle v18). OBS-1 note in
  README updated — the "pending" was only because the v18 repo was not on disk at the
  time of the original note; v18 indexing is fully supported.

## [0.10.0] — 2026-05-23 — Final-stretch: pre-reindex enrichment + agent-convenient output + multi-tenant enforcement gate

One PR (`feat/osm-final-stretch`). Tool surface stays **24** (the module-dependency
capability is a `module_inspect(method='dependencies')` kind, not a new tool). One
Postgres migration (`m13_003`). **OPS follow-up (admin):** after deploy, run the full
reindex v8→v19 — Group A adds new graph/embedding data that is populated only on
re-index. The cross-tenant leak test is the release gate.

### Added — Group A (reindex-forcing graph/embedding enrichment)
- **v19 split-ORM core coverage (A1)** — `parser_odoo_core` resolves the v19 `odoo/orm/`
  package: the `Command` enum keeps its v18 qname `odoo.fields.Command` (via
  `orm/commands.py`, so `api_version_diff` sees a moved file, not a remove+add), plus a
  curated v19 allow-list (`_V19_CURATED_FILES`) for `Domain`/`DomainAnd`/`DomainOr`
  (`orm/domains.py`) and `TableObject`/`Constraint`/`Index`/`UniqueIndex`
  (`orm/table_objects.py`). ~48 internal domain helpers excluded.
- **Neo4j node/edge enrichment (A2)** — `Method.docstring`; `Module.auto_install` /
  `.application` / `.category` / `.external_python` / `.external_bin` (manifest) +
  `.repo_url` / `.repo_id` (repo provenance, threaded pipeline→registry→writer); new
  `(:Method)-[:USES_FIELD]->(:Field)` (direct `self.<field>` access) and
  `(:Method)-[:DEPENDS_ON_FIELD]->(:Field)` (`@api.depends`) edges, best-effort MATCH
  (no stub fields).
- **`Field.string` + `Field.help` (A2-followup)** — field label + help text captured
  (era2 kwarg/positional, era1 best-effort) + persisted + rendered in `resolve_field`.
- **pgvector embeddings provenance (A3) — migration `m13_003`** — `line_start`, `repo`,
  `repo_id` columns; method/field chunks now carry the REAL source `.py` path (was the
  module dir). `parser_xml`/`parser_qweb` switched to lxml for `.sourceline`.

### Added — Group B (agent-convenient tool output)
- **Render existing provenance/intent (B1)** — `resolve_field` (comodel/label/help),
  `resolve_method` (signature/convention), `describe_module` (repo + path),
  `list_js_patches` (file_path), `list_owl_components` (template), `list_fields`
  (ttype/stored/compute/comodel), `find_deprecated_usage` (repo), `validate_domain`
  (did-you-mean typo suggestion).
- **Render new data + module dependencies (B2)** — surfaces docstring / repo_url /
  manifest-deps / embeddings file+line / field-level `USES_FIELD` impact;
  `module_inspect(method='dependencies')` returns the transitive `DEPENDS_ON` closure +
  per-dependency repo + topological load order.

### Added — Group C (multi-tenant enforcement — ADR-0034 WI-3/WI-4, RELEASE GATE)
- **`resolve_tenant_scope(tenant_id)` (C1)** — `(own, shared)` profile sets (own = the
  tenant's profiles; shared = all `tenant_id IS NULL` global base), 60s-cached.
- **Fail-closed Neo4j filter at all 61+4 Cypher sites (C2)** — uniform fragment
  `($own IS NULL OR all(__p IN <alias>.profile WHERE __p IN $own OR __p IN $shared))`:
  a node is granted iff every profile on it is own-or-shared, so another tenant's
  base-tagged private node is denied and a same-name collision fail-closes. `admin`
  (own=None) stays unrestricted; the optional `$profile_name IS NULL OR` bypass is
  fully removed. `_latest_version` + `find_override_point` now scoped too.
- **pgvector + list-tool scoping (C3/C4)** — `find_examples` / `find_style_override`
  filter `profile_name = ANY(own ∪ shared)` (`suggest_pattern` exempt — global
  catalogue); `list_available_versions` / `list_available_profiles` tenant-scoped.
- **Cross-tenant leak test (C6) — `tests/test_cross_tenant_isolation.py`** — the release
  gate: a tenant sees its own + the shared base, never another tenant's private node
  (with or without an explicit `profile_name`); spec data + admin stay unrestricted.

### Changed
- **ADR-0034 amendment** — records WI-3/WI-4 shipped; documents the pooled MERGE-key
  same-name collision limitation + the operator namespacing convention (proper
  MERGE-key discriminator = deferred REC-8 RFC); D6 Postgres RLS deferred to WI-7
  (the SQL filter is the read-guard; RLS needs `FORCE` + a non-owner read role).
- **`profile_name` is now ADVISORY** (M13 supersedes ADR-0029 "profile is convenience,
  not authz"): the tenant boundary is the isolation mechanism. The pre-M13
  `resolve_view` profile-filter test updated to the new semantics.
- **ADR-0005** corrected (v19 had a residual `Command` gap, now fixed);
  `bootstrap_versions.json` v11 `3.3.4`→`3.3.5`; 4 stale TASKS.md markers de-drifted;
  reindex runbook gains v19/provenance verification queries.

### Notes
- **DEFERRED:** Postgres RLS (WI-7), FERNET secrets manager, M10B Stripe, Prometheus
  histogram, nonce-CSP, VN persona docs + the cross-repo `odoo-mcp-client` mirror for
  `module_inspect(method='dependencies')`.

## [0.9.1] — 2026-05-22 — M13 pre-reindex wave: DB schema + multi-tenant foundation + git integrity

Eight work items (WI-A/B/C/D/E/G/H/I). No new MCP tools; tool surface remains **24**. Two Postgres migrations (`m13_001`, `m13_002`). Admin must run `python -m src.db.migrate` before deploying services, then execute the full reindex runbook.

### Added
- **License policy engine — ADR-0036** (WI-A) — `src/constants.py` `LICENSE_POLICY` config map assigns each license class an action (`serve` / `ingest_flagged` / `skip`). Default: OEEL-1 → `skip` (Viindoo's Odoo SA obligation); copyleft + OPL-1 + unknown → `serve`. `src/indexer/parser_python.py` extracts `license` + `copyright_owner` into `ModuleInfo`; `src/indexer/registry.py` enforces the policy at `build_registry()` (single chokepoint); `src/indexer/writer_neo4j.py` persists `Module.license` + `.copyright_owner` + `.license_notice`. MCP tool output surfaces `license_notice` for skipped/restricted modules — never a silent gap. Config flip (`OEEL-1 → serve`) exposes content with no code change. Test coverage: `tests/test_license_policy.py` (287 lines). Known OEEL-1 modules (skipped by default): v15/v16 — `l10n_it_edi_website_sale`; v17 — `account_payment_term` + `l10n_it_edi_website_sale`; v18 — `certificate`, `l10n_hr_edi`, `l10n_it_edi_website_sale`, `l10n_jo_edi_pos`, `project_hr_skills`; v19 — same minus `l10n_it_edi_website_sale`.
- **`embeddings.profile_name` column — migration m13_001** (WI-B) — `migrations/m13_001_embeddings_profile_name.sql`: `ALTER TABLE embeddings ADD COLUMN profile_name TEXT`; UNIQUE constraint updated; `idx_embeddings_filter` updated. `EmbeddingChunk` dataclass gains `profile_name`; INSERT and per-module DELETE in `src/indexer/writer_pgvector.py` updated. Profile-scoped chunk writes now active. **Postgres RLS deferred** — enforcement (WI-4 choke point) ships in the next enforcement wave. Test coverage: `tests/test_writer_pgvector.py` (142 lines new).
- **`tenants` table + tenant_id FKs + repos uniqueness — migration m13_002** (WI-C) — `migrations/m13_002_tenants_and_fks.sql`: `CREATE TABLE tenants`; `ALTER TABLE api_keys / profiles / ssh_key_pairs ADD COLUMN tenant_id` (FK `ON DELETE CASCADE`, `NULL` = shared/global); `ssh_key_pairs.key_type TEXT CHECK ('deploy_key','access_key')`; `repos` UNIQUE narrowed to `(url, branch, profile_id)` (allows cross-profile duplicates). Backward-compatible — existing rows default `NULL`. Test coverage: `tests/test_db_migrate.py` extended (191 lines total).
- **RelaxNG XML validation → `:LintViolation` nodes** (WI-E) — `src/indexer/parser_xml.py` post-parse step validates each view (v15+) against the version-exact RelaxNG schema read directly from the indexed Odoo source tree at index time (`<core_repo>/odoo/addons/base/rng/<view_type>_view.rng`) — no vendored copy, so every version validates against its own grammar. Correctness is driven purely by file existence: v15-v17 ship `tree_view.rng`, v18-v19 ship `list_view.rng` (Odoo renamed `<tree>` → `<list>`); `<include href>` resolves relative to the same source dir. Errors surface as `:LintViolation` nodes linked via a `(view)-[:HAS_VIOLATION]->(lv)` edge. `lint_check(language='xml')` returns the graph's RelaxNG `:LintViolation` nodes for a version (the `code` argument is not used for xml — this is corpus-level, not snippet-level, linting). Test coverage: `tests/test_relaxng_violations.py` (242 lines) + `tests/test_relaxng_violations_unit.py` (self-contained CI-safe RNG fixtures under `tests/fixtures/rng/`).
- **Git-URL-only repo registration + server-managed `local_path`** (WI-G) — `src/db/repo_registry.py` + `src/web_ui/routes/repos.py`: repos registered by git URL only; `local_path` derived server-side; `tenant_id` FK propagated on creation. Per-profile UNIQUE(url, branch, profile_id) allows the same URL to be registered under different profiles.
- **Known_hosts pinning + strict host checking** (WI-H/WI-9) — `src/git_utils.py`: replaces `StrictHostKeyChecking=accept-new` with a pre-populated pinned known_hosts for GitHub/GitLab/Bitbucket + `StrictHostKeyChecking=yes`. Eliminates TOFU MITM exposure + concurrent known_hosts write race at multi-tenant scale. **MED-2 onboarding constraint:** self-hosted forges require their SSH host key be added to the pinned file as a one-time step. Per-repo Postgres advisory lock (`lock_id` from `repo_id`) wraps every mutating git op (clone/fetch/reset). `git fetch` + `git reset --hard origin/<branch>` refresh path added. Test coverage: `tests/test_git_hardening.py` (487 lines).
- **Self-service deploy-key endpoint** (WI-I/WI-6) — `GET /api/tenant/deploy-key` (`src/web_ui/routes/deploy_key.py`): X-API-Key → tenant_id scoped; returns non-secret public key + add-as-deploy-key instructions; cross-tenant-safe (a key can only read its own tenant's deploy key). Test coverage: `tests/test_tenant_deploy_key.py` (393 lines).

### Changed
- **`verify_api_key` returns `tenant_id`** (WI-D) — `src/db/auth_registry.py` extended; `src/mcp/middleware.py` writes `request.state.tenant_id`; `src/mcp/tool_log_middleware.py` threads tenant context; tool-context thread-local in `src/mcp/server.py` exposes it. Legacy `tenant_id NULL` keys behave as admin/global (only unscoped path). **No read-side filtering yet** — enforcement deferred to WI-3/WI-4. Test coverage: `tests/test_tenant_id_plumbing.py` (397 lines).

### Notes
- No new MCP tools. Tool surface remains **24**. `GET /api/tenant/deploy-key` is a REST endpoint, not an MCP tool.
- **Read-enforcement DEFERRED:** WI-3 (`resolve_allowed_profiles`) + WI-4 (mandatory 61-site filter) + cross-tenant leak-test release gate ship in the next enforcement wave.
- **Verified Cypher site count for WI-4 scope:** 61 user-data Cypher query sites (57 in `src/mcp/server.py` + 4 in `src/mcp/orm.py`) PLUS 3 embeddings queries with no Neo4j filter (`find_examples`, `find_style_override`, `suggest_pattern`). The "~27 sites" figure in ADR-0034 is a pre-survey estimate; correct figure is 61 + 3.
- **OPS follow-up (admin):** `python -m src.db.migrate` to apply m13_001 + m13_002; then run full reindex v8→v19 per `docs/deploy/reindex-v8-v19-runbook.md` (needed for license/copyright_owner backfill + LESS nodes + LintViolation nodes + profile_name backfill on embeddings).

---

## [0.9.0] — 2026-05-22 — Reindex-prep DB-impact wave v8→v19

Bundled under PR #160. Six parser/indexer fixes that require a full reindex v8→v19 to take effect. No new MCP tools; tool surface remains 24.

### Added
- **LESS stylesheet indexing for v8-v11** (WI-3) — `src/indexer/parser_less.py` (regex-based, matching the `parser_scss` approach — no `tree-sitter-less` available on PyPI). Produces `:Stylesheet {language: "less"}` Neo4j nodes, `:IMPORTS` edges for `@import` chains, and `chunk_type='less'` pgvector embeddings (selectors, variables, mixins, imports, raw fallback). `find_examples` and `find_style_override` now accept `less` as a filter. `VALID_CHUNK_TYPES` in `src/constants.py` extended with `"less"`. ADR-0025 addendum added. Test coverage: `test_parser_less.py` (534 lines).
- **Curated `odoo.tools` CoreSymbol coverage — ADR-0033** (WI-4) — 12 `spec_data/tools_symbols_X.0.json` files (v8-v19) with curated `tool_export` CoreSymbols (not auto-parsed — manual curation for accuracy). New `src/indexer/parser_tools_symbols.py` loader. Enables: `lookup_core_api("odoo.tools.SQL","16.0")` = not-available; `"17.0"` = stable. `_DEPRECATED_API_SYMBOLS` expanded from 14 → 19 entries: +4 `image_resize_image*` (removed v13, `image_process` replacement) + `pycompat` (dropped from `odoo.tools.__init__` v19). `safe_eval` dedup: parsed CoreSymbol wins over curated when both exist. Test coverage: `test_parser_tools_symbols.py` + `test_tools_symbols_integration.py`.
- **v8/v9 CLICommand nodes from `parser_cli`** (WI-2) — `parser_cli.py` now resolves `openerp/` paths for v8/v9 (via `_PKG_PREFIX_REGISTRY`, see WI-6 below) and loads the static `commands` array from `spec_data/cli_flags_8.0.json` / `cli_flags_9.0.json` (the `"commands"` key inside each file) to produce `CLICommand` nodes. Test coverage: `test_parser_cli.py` extended with v8/v9 fixtures.
- **Lint rules ≥50/version for v10-v19** (WI-5) — all 10 `spec_data/lint_rules_X.0.json` files (v10-v19) expanded to ≥50 curated rules. `test_lint_rules_minimum_count.py::test_minimum_50_per_version` passes. v8/v9 remain at curation baseline (era1 scarce source data, expected).
- **`VersionRegistry` shared abstraction — ADR-0032** (WI-6) — `src/indexer/version_registry.py`: `VersionRegistry(min_major, max_major|None, handler)` — first-match wins, sorted by `min_major` ascending. Three registries wired: `_ERA_REGISTRY` (parser_python — era1/era2), `_PREFIX_REGISTRY` (parser_odoo_core — openerp//odoo/ prefix), `_OWL_ENABLED_REGISTRY` (parser_js — OWL v14+). `parser_cli` also gets `_PKG_PREFIX_REGISTRY`. Adding Odoo v20 behaviour is a 1-line registry append. Behavior-preserving: all existing era1/era2/era3 tests pass unchanged. OWL guard fails-soft on unparseable/`"unknown"` version (returns `None` = skip) vs prior `int()` which would raise. Test coverage: `test_version_registry.py` (216 lines).

### Fixed
- **v18/v19 generic field classes now classify as `field_type`** (WI-1) — `parser_odoo_core.py` detects `ast.Subscript` (e.g. `Field[int]`, `Field[str]`) in addition to `ast.ClassDef` when classifying CoreSymbols as `kind='field_type'`. Before this fix, v18/v19 generic field classes (`Integer`, `Many2one`, `Char`, etc.) were missing from the CoreSymbol graph after Odoo introduced generic field syntax. Test coverage: `test_parser_odoo_core.py` extended with Subscript fixtures.
- **PR #160 review fixes** — `VALID_CHUNK_TYPES` now includes `"less"` (was missing from initial WI-3 commit); `safe_eval` CoreSymbol dedup: parsed wins over curated (prevents duplicate nodes when both exist); LESS variable regex (`_RE_LESS_VAR`) uses a line-anchored negative lookahead to exclude CSS at-rule keywords (`import`, `media`, `charset`, `keyframes`, etc.) — the lookahead uses `(?![\w-])` so that variable names whose first token happens to start with a keyword prefix (e.g. `@media-breakpoint-xs`, `@page-header-height`) are still captured as variables; `parser_cli` registry wired via `_PKG_PREFIX_REGISTRY` (consistency with WI-6 pattern).

### Changed
- **`bootstrap_versions.json` corrected** (WI-7 docs) — v11 Bootstrap version `"4.0"` → `"3.3.4"` (v11 ships Bootstrap 3.3.4, not 4.x; v11 was the LESS→SCSS/Bootstrap 4 transition version but the actual shipped library is 3.3.4); v17 Bootstrap version `"5.3"` → `"5.1.3"` (precise patch version). The `site/src/pages/bootstrap.astro` page reads this file dynamically and inherits the correction automatically.
- **ADR drift corrections** — ADR-0002 §3 `_DEPRECATED_API_SYMBOLS` count updated 14 → 19; ADR-0025 `language` enum extended to `"css"|"scss"|"less"`, `mixin_count` now documented for LESS too, LESS addendum section added; ADR-0032 Consequences note added for OWL fail-soft robustness.
- **`view_type` docstrings** — `src/mcp/dto.py` `ResolveViewOutput.view_type` + `src/mcp/server.py` `_list_views_core` + `model_inspect`/`module_inspect` Args blocks now mention `'list'` (v18+ tag alias for `'tree'`). No logic change.

### Notes
- No new MCP tools. Tool surface remains 24. No Postgres migration required.
- **OPS follow-up (admin, after deploy):** run the full reindex v8→v19 per `docs/deploy/reindex-v8-v19-runbook.md`. Covers: `index-core` v8-v19 (tools symbols + LESS nodes + CLICommand v8/v9 + lint rules ≥50 + field_type v18/v19 fix); `index-repo --all --full` (LESS nodes + mth.depends backfill); Cypher cleanup (OWLComp pre-v14 + snap_mod); `reembed-stubs` per profile.

---

## [Merged into v0.9.1] — M10C Polish Wave (PR #159)

> **Note:** This block was recorded as `[Unreleased]` before v0.9.1 was cut. All changes
> listed here are included in the `[0.9.1]` release below (shipped untagged — see release
> policy note at the top of this file).

### Added
- **`reembed-stubs` CLI subcommand** (`python -m src.indexer reembed-stubs --profile <name>`) — enumerates modules where `field_count > 0` but `embeddings_count == 0` via `LEFT JOIN embeddings`, re-runs `make_chunks` + `write_module_embeddings`; idempotent; log line summarises count + total embed calls per ADR-0010. (WI-3)
- **`audit-repo` CLI subcommand** (`python -m src.indexer audit-repo --profile <name> --output audit.json`) — emits a per-module JSON coverage report (field count, method count, embedding count, last indexed at) to the path given by the required `--output` flag. Closes M10 Quick Win "CLI batch audit". (WI-3)
- **`GET /api/repos/{id}/core-symbol-counts`** — new FastAPI endpoint returning per-version CoreSymbol counts for a repo; used by the admin UI core-index status column. Auth-gated, admin only. (WI-5)
- **Admin UI "Core Index" column** (`site/src/components/RepoTable.astro`) — per-version CoreSymbol count badge in `/admin/repos`, fetched from the new API endpoint above. Prevents user confusion between "repo indexed" and "core symbols indexed". (WI-5)

### Changed
- **`parser_odoo_core.py` body-level `DeprecationWarning` detection** — method body AST walk (`_has_body_level_deprecation_warning`) now detects `warnings.warn(...)` calls where `DeprecationWarning` appears as any positional arg or as the `category=` keyword (e.g. `warnings.warn("...", DeprecationWarning, stacklevel=2)`). After re-index, `lookup_core_api("name_get", "17.0")` returns `status='deprecated'` instead of incorrect `'stable'`. Detection tightened in review-followup (matches only `warnings.warn`, not `logger.warn`/`self.warn`). (WI-2)
- **`parser_js.py` OWLComp pre-v14 guard** — `_extract_era3_patches` returns early when `major < 14`, symmetric with the existing `_extract_era3_components` guard. Prevents new anachronistic `__unresolved__` OWLComp stubs being written to Neo4j for v8-v13 repos on future reindex. Existing 239 stubs require a one-time Cypher cleanup (see Full Reindex Runbook). (WI-1)
- **`admin_audit_log` legacy column drop** — `actor_id`, `target_id`, `detail_text` columns removed via migration `m9_010_drop_audit_legacy_columns.sql`; dual-write removed from `AuthRegistry.log_audit()` (now canonical-only INSERT). All consumers use the canonical columns `actor`, `action`, `target`, `success` (+ `detail` JSONB via `src.db.audit.write_audit_log`). (WI-4)

### Fixed (review-followup)
- N+1 query hoist in `core-symbol-counts` endpoint - single Cypher query replaces per-version round-trips.
- Neo4j driver close guard in `core-symbol-counts` to prevent connection leaks on error paths.
- Version sort uses `toFloat(v)` in Cypher (not lexicographic) — consistent with ADR-0013 tiebreak policy.
- Migration file renamed `0006_drop_audit_legacy_columns.sql` → `m9_010_drop_audit_legacy_columns.sql` for yoyo ordering consistency.
- Body-level `DeprecationWarning` AST match tightened in `parser_odoo_core.py` to require the callable be exactly `warnings.warn` (`ast.Attribute` `attr=='warn'` with `func.value` Name `'warnings'`) — avoids false positives from `logger.warn`/other `.warn` calls.
- Docstrings corrected for `core_symbol_counts` and `log_audit` to match actual behaviour.

### Notes
- No new MCP tools in this release. Tool surface remains 24.
- **OPS follow-up (admin, weekend):** run `python -m src.db.migrate` to apply `m9_010`; then run full reindex v8-v19 (see Full Reindex Runbook in `docs/deploy/m10-postmerge-ops.md`) to backfill `mth.depends` + correct `name_get` status + clear pre-v14 OWLComp stubs.

---

## [0.8.0] — 2026-05-21 — M10.5 Phase 2: ORM validation tools

### Added
- **`resolve_orm_chain(model, dotted_path, odoo_version)`** — new MCP tool. Walks a dotted field path (e.g. `partner_id.country_id.code`) hop by hop across the indexed Field graph, returning the terminal field type or a `BROKEN` line naming the first unresolved hop. Handles ORM magic fields (`create_uid` → `res.users`, etc.) and inherited fields reached via `INHERITS`/`DELEGATES_TO` (e.g. `message_ids` from a `mail.thread` mixin).
- **`validate_domain(model, domain, odoo_version)`** — new MCP tool. Parses a domain literal and validates each `(field_path, operator, value)` term: every field-path hop must resolve, and the operator must be valid for the version. Operator validity is **version-aware** (cross-version survey v8→v19): `parent_of` from v9, `any`/`not any` only from v17, v19 access-rights variants (`any!`/`not any!`). Logical connectors (`&`, `|`, `!`) are skipped.
- **`validate_depends(model, method, odoo_version)`** — new MCP tool. Reads the indexed `@api.depends('a.b', ...)` arguments of a compute method and validates each dependency path; flags depends on `id` (Odoo raises `NotImplementedError`) and suggests the closest field name for typos. Era1 (v8/v9, no decorator depends) surfaces a clear "no @api.depends" note.
- **`validate_relation(model, field, target_model, odoo_version)`** — new MCP tool. Asserts a field is a many2one/one2many/many2many whose comodel is `target_model` (or a subtype via inheritance); reports the actual comodel on mismatch and suggests the closest field name when missing.
- **`MethodInfo.depends` graph property** (M10.5 Phase 2 data layer) — parser now extracts `@api.depends` string args (era2 AST; lambda/callable args skipped as non-static; era1 has none); writer persists `mth.depends` in Neo4j. Powers `validate_depends`.
- **`valid_domain_operators(odoo_version)` + `RELATIONAL_TTYPES`** in `src/constants.py` — version-keyed domain operator sets; unknown/sentinel versions return a permissive superset (no false positives).

### Changed
- **Tool surface 20 → 24** — four ORM-validation tools added. `tools/list` now reports 24 tools. The four tools read version-tagged graph nodes, so they are version-agnostic; the only version-aware logic is the domain operator set and the era1 depends gate.

### Notes
- Implementation in new module `src/mcp/orm.py` (primitive `_traverse_field_chain` + 4 impls), mirroring `src/mcp/inspect.py` (late-import of `server` to avoid a circular dependency).
- **Ops follow-up:** run `python -m src.indexer index-repo --all --full` on prod to backfill `mth.depends` for existing Method nodes (mirrors the M10.5 Phase 1 `comodel_name` reindex).
- **Cross-repo follow-up:** routing matrix EN+VI + adapters/persona skills for the 4 ORM tools need updating at [Viindoo/odoo-mcp-client](https://github.com/Viindoo/odoo-mcp-client) (the client hand-mirrors the server tool surface — no generator).

---

## [0.7.1] — 2026-05-21

### Fixed

- **Superset filter parity:** `model_inspect` now forwards `kind` (method='fields') and `view_type` (method='views') to the underlying enumeration impls; `module_inspect` now forwards `view_type` (method='views'), `bound_model` (method='owl'), and `era` + `target` (method='js'). Completes the filter-forwarding started by `from_module` in 0.7.0 — the supersets now expose every filter the removed flat tools had (ADR-0028).

---

## [0.7.0] — 2026-05-21 — M10A + M10.5-P1: stylesheet tools, magic fields, from_module, noqa, comodel_name

### Added
- **`resolve_stylesheet(module, odoo_version)`** (M10A) — new MCP tool (#19). Returns the full stylesheet chain for a module: file path, import graph, CSS custom properties / SCSS variables. Output follows ADR-0023 tree-grammar contract.
- **`find_style_override(selector_or_variable, odoo_version)`** (M10A) — new MCP tool (#20). Traces which module last re-declares a CSS custom property or overrides a selector across the indexed stylesheet graph.
- **Magic-fields `<builtin>` prelude** (M10A D2) — `resolve_model`, `list_fields`, `resolve_field` now include a synthetic `<builtin>` section listing `id`, `display_name`, `create_uid`, `create_date`, `write_uid`, `write_date` for all `models.Model` subclasses. Source-of-truth: `src/constants.py::MAGIC_FIELDS`. Not written to Neo4j; injected at query time.
- **`from_module` param** (M10A D3) — `model_inspect` (kind=fields) and `entity_lookup` (kind=field) accept an optional `from_module` argument to restrict field declarations to those originating from a specific module.
- **`noqa` suppression in `lint_check`** (M10A D4) — inline `# noqa: <rule_id>` comment suppresses the matching lint rule for that line. Multiple rules: `# noqa: ORM001,ORM002`. Bare `# noqa` suppresses all rules on that line.
- **`Field.comodel_name` graph property** (M10.5 Phase 1) — `FieldInfo.comodel_name: str | None` dataclass field; parser extraction for `fields.Many2one`/`One2many`/`Many2many` (era1 text-regex + era2 AST); writer persists `f.comodel_name` in Neo4j. Enables M10.5 Phase 2 ORM validation tools.

### Changed
- **Tool surface 18 → 20** (M10A D5+D6) — two stylesheet tools added. `tools/list` now reports 20 tools.

### Notes
- PR #156 — includes code-review fixes: model-scoped field dedup, `(none)`-sentinel for missing comodel, hint-variable naming, stylesheet tree-grammar contract + batch Cypher, header decoration for builtin prelude.
- Cross-repo follow-up: routing matrix EN+VI for `resolve_stylesheet` / `find_style_override` needs update at [Viindoo/odoo-mcp-client](https://github.com/Viindoo/odoo-mcp-client/blob/master/docs/reference/mcp-tool-routing.md).
- M10.5 Phase 1 data layer: run `python -m src.indexer index-repo --all --full` on prod to backfill `comodel_name` for existing Field nodes.

## [0.6.0] — 2026-05-21 — v0.6: remove 10 deprecated flat tools (ADR-0028 timeline)

### Added
- `model_inspect` / `module_inspect` now accept `start_index` + `limit` and forward them to the underlying field/method/view/owl/qweb/js listings — preserves the paginated drill-down that the removed flat `list_*` tools provided (the pager continuation hint now names a superset that actually paginates).

### Removed
- Removed 10 deprecated flat MCP tools (ADR-0028 deprecation timeline): `resolve_model`, `resolve_field`, `resolve_method`, `resolve_view`, `list_fields`, `list_methods`, `list_views`, `list_owl_components`, `list_qweb_templates`, `list_js_patches`. Tool surface 28 → 18. Use the `model_inspect` / `module_inspect` / `entity_lookup` supersets instead.

### Fixed
- `resources/read` now honours `set_active_version` — added `on_read_resource` hook to `UsageLogMiddleware` so the sticky per-API-key version applies to `odoo://` resource reads, not just tool calls. [WI-B1]
- `set_active_version` / `set_active_profile` validate inputs — pinning a non-indexed version or unknown profile returns an error tree listing valid options instead of silently falling back. [WI-B2]
- Surviving tools' next-step/pager hints + `TRIGGER/PREFER/SKIP` docstrings no longer reference the removed flat tools — all redirected to the `model_inspect` / `module_inspect` / `entity_lookup` supersets (caught + fixed in-PR by the code-review pass).

### Changed
- ADR-0029 amended: `set_active_profile` documented as default-arg convenience, not an access-control boundary.

---

## [0.5.0] — 2026-05-21 — M10.5 + M11 tool UX · go-live deploy · open-core split · security hardening

Consolidated release covering all work since v0.4.1: the M10.5 + M11 tool-UX/architecture batch, the go-live production deploy, the M9 Coverage Fill + RBAC follow-ups, the open-core repo split with AGPL license metadata, the internal-data security purge, and SPDX/housekeeping. Sub-sections below are grouped by theme and date.

### Housekeeping — SPDX headers + script fix + ADR-0031 (2026-05-21)
- [SPLIT] Housekeeping: added SPDX-License-Identifier: AGPL-3.0-or-later headers to all 200 `tests/**/*.py` and 6 `scripts/` files (`.py` + `.sh`). Fixed `add-spdx-headers.sh` `prepend_py()` to insert SPDX as line 2 when shebang is present (preserves shebang executability). Extended script to cover `tests/`, `scripts/*.py`, and `scripts/*.sh` targets. Added ADR-0031 (python-dotenv auto-load at CLI entry points) to `CLAUDE.md` ADR list.

### Security — purge internal deployment data (2026-05-20)
- [SECURITY] Purged private Viindoo deployment topology (private repo names, seed roster, version presets) from the public repository. Master-data seed roster removed; profiles and repos are now created by admins via the web UI or JSON API. History rewrite applied.

### Open-core repo split + AGPL license metadata (2026-05-20)
- [SPLIT] Moved MIT plugin + client docs to Viindoo/odoo-mcp-client. Server repo retains AGPL-3.0 backend + Astro web UI. Added SPDX-License-Identifier: AGPL-3.0-or-later headers across all 88 `src/**/*.py` files and 42 `site/src/**` files (.ts/.tsx/.astro). Added license field to `pyproject.toml` and `site/package.json`. Added copyright + applicability notice atop `LICENSE`. Added `NOTICE` (Viindoo trademark statement + common_passwords attribution) and `data/common_passwords.txt.LICENSE`.

### Post-0.4.1 hardening + go-live deploy + M9 Coverage Fill + M9 RBAC follow-up (2026-05-18)

6 PRs merged after v0.4.1. Production deployed at PR #119 / commit `3f081b9` (admin-invite signup model active). PR #120 (M9 Coverage Fill) + PR #121 (docs signoff) merged but not yet deployed to prod. Two post-deploy hotfixes shipped 2026-05-18 — PR #124 (`init_pool` ordering in seed_patterns CLI) and PR #125 (CLIFlag null command_name MERGE bug surfaced when running `index-core` against M9 curated spec_data). PR #<TBD> (M9 RBAC follow-up) in progress.

### Migration 0004 self-contained SQL rescue (PR #117)

#### Added
- `migrations/0004_add_missing_version_profiles.sql` seeds all 12 root CE profiles (`odoo_8` through `odoo_19`) with `ON CONFLICT (name) DO NOTHING`. SQL is self-contained for DBA-only rescue paths (no Python required).
- `src/db/seed_master_data.py` remains source of truth for the CE root profiles and still handles 2-pass FK inserts for hierarchical profiles.

#### Tests
- Profile-touching tests migrated to distinct test names (`test_root_99`, `test_mid_99`, `test_leaf_99` at version 99.0) or switched to a seeder-only fixture profile for conflict-test scenarios.
- Seed count assertion in `test_master_data_seed.py` bumped 5 → 12.

### Security headers — CSP + Permissions-Policy (PR #118)

#### Added — closes M9 CSP gap (memory: m9_csp_permissions_policy_gap.md)
- FastAPI `_SecurityHeadersMiddleware` injects `Content-Security-Policy: default-src 'none'` + `Permissions-Policy` on every JSON-API response (ADR-0015 — JSON-only, never serves HTML).
- Astro SSR `_addSecurityHeaders()` emits per-path tighter CSP on every SSR response (`/admin/*`, `/signup`, `/verify-email`, `/reset-password`). `script-src 'self' 'unsafe-inline'` because Astro inlines small page scripts.
- Edge nginx/Caddy emits permissive superset CSP that covers prerendered static pages (`/`, `/pricing`, `/bootstrap`, `/benchmarks`).
- 8 regression tests in `TestSecurityHeadersFastAPI` replace nginx-placeholder `TestNginxHeadersDocumented`.

#### Notes
- Nonce-based CSP migration tracked as M10 followup.

### Go-live batch — writer profile + MFA sync + backup CLI + /api/health (PR #119)

5 commits squashed: 4 WIs (Pattern 1 orchestration) + 1 followup commit (Opus review HIGH fixes + boil-the-lake findings + sanitization). Verified end-to-end on production 2026-05-17 (deploy + post-deploy ops phase). See PR description + `docs/deploy/pre-launch-checklist.md` followups #12-#15 for known gaps.

#### Fixed — WI-1 indexer writer + parser_js + ADR-0016 D7
- `src/indexer/writer_neo4j.py`: 6 placeholder MERGE sites (Module dep, Model INHERITS, Model DELEGATES_TO, View INHERITS_VIEW, QWebTmpl EXTENDS_TMPL, OWLComp PATCHES) now inherit the referencing module's profile array:
  - `ON CREATE SET <node>.profile = $profiles` on first MERGE.
  - `ON MATCH SET <node>.profile = [x IN coalesce(<node>.profile, []) WHERE NOT x IN $profiles] + $profiles` on subsequent MERGEs — UNION semantics mirroring real-node pattern from commit `4ff56a8` (prevents clobber when profile B references a stub previously created for profile A).
- `src/indexer/writer_neo4j.py`: 3 resolver MATCH sites (INHERITS Model, DELEGATES_TO Model, PATCHES OWLComp) now exclude `__unresolved__` stubs via `WHERE NOT coalesce(<var>.unresolved, false)` — symmetric with existing INHERITS_VIEW + EXTENDS_TMPL pattern. Without this, second referencer would resolve INHERITS to first referencer's stub and skip the union write.
- `src/indexer/parser_js.py`: `_extract_era3_components()` returns early when `int(odoo_version.split('.')[0]) < 14` — OWL framework only exists v14+.
- `docs/adr/0016-profile-hierarchy-and-neo4j-isolation.md`: new section **D7 — Stub node ownership policy** documenting the UNION pattern + 6 writer sites + future-contributor guidance.

#### Fixed — WI-2 webui auth MFA sync
- `src/web_ui/routes/totp.py`: `_enable_totp()` and `_delete_totp()` now also `UPDATE webui_users SET mfa_enabled = TRUE/FALSE WHERE id = %s` in the same transaction as the `totp_secrets` write. Login still gates on `totp_secrets.enabled`; users column is now authoritative for queries.
- `migrations/m9_009_backfill_mfa_enabled.sql`: idempotent symmetric reconciliation — sets TRUE for users with `totp_secrets.enabled=TRUE`, FALSE for any user `mfa_enabled=TRUE` without a matching TOTP row. Followup commit added the FALSE-reset half (boil-the-lake F).

#### Added — WI-3 backup CLI + systemd + runbook
- `src/cli.py` `_get_pg_dsn()`: refactored to use `config.from_env_or_ini("PG_DSN", "database", "pg_dsn")` helper (consistent with rest of codebase).
- `src/cli.py` `_resolve_postgres_tool(tool)`: new helper returns `[tool]` if `shutil.which` finds it locally, else `["docker", "exec", "-i", "-e", "PGPASSWORD", container, tool]` (PGPASSWORD forwarded via `-e VAR` syntax — host env propagates into container). Container name from `POSTGRES_CONTAINER` env, default `odoo-semantic-mcp-postgres-1`.
- `src/cli.py` `_resolve_neo4j_tool(tool)`: parallel helper for Neo4j tools (`neo4j-admin database dump`). Container env `NEO4J_CONTAINER`, default `odoo-semantic-mcp-neo4j-1`. No PGPASSWORD bleed.
- `src/cli.py` `_cmd_backup` pg_dump: stdout redirect (`stdout=open(pg_out, "wb")`) instead of `-f <host_path>` so docker-exec'd pg_dump pipes output back to host. psql restore paths already use stdin redirect (no change needed).
- `docs/deploy/odoo-semantic-backup.service` + `.timer` + extended `logrotate.d/odoo-semantic` + bilingual `backup-runbook.md`. Systemd unit uses canonical placeholders (`User=odoo-semantic` + `/opt/odoo-semantic-mcp`) per public-repo convention; `ExecStart` wraps in `/bin/sh -c '... $(date +%Y%m%d-%H%M%S) ...'` so timestamp expands per run (systemd `%` specifiers don't include strftime).
- 4 new docker-fallback tests in `test_backup_cli_docker_fallback.py` + 4 new Neo4j docker-fallback tests in `test_neo4j_cli_docker_fallback.py` + 5 existing CLI tests patched to mock `shutil.which` (environment-sensitive baseline).
- `migrations/m9_007_totp_secrets.sql` stale comment ("no mfa_enabled needed in webui_users") replaced with reference to WI-2 m9_009 sync.

#### Added — WI-4 /api/health auth-exempt endpoint
- `src/web_ui/app.py` `GET /api/health` returns `{"status": "ok", "version": "<__version__>"}` HTTP 200.
- `src/web_ui/middleware.py` `_EXEMPT_EXACT` set includes `/api/health` so unauthenticated requests bypass `AuthRequiredMiddleware`. Loopback-only + security header middlewares still apply.
- `src/_version.py`: new single-source version reader via `importlib.metadata.version("odoo-semantic-mcp")` with `PackageNotFoundError` fallback (no hardcoded duplication of `pyproject.toml`).
- 1 new TestClient test asserting unauthenticated 200 + `status` + `version` keys.

#### Fixed — Followup commit consolidates Opus review HIGH findings + 6 boil-the-lake fixes
- Docker-exec pg_dump no longer writes `-f <host_path>` inside container (loses output). Now uses stdout redirect.
- PGPASSWORD forwarded into container via `docker exec -e PGPASSWORD` (host env override didn't reach pg_dump inside).
- systemd `osm-%%Y%%m%%d-%%H%%M%%S.tar.gz` placeholder fixed: ExecStart wraps `/bin/sh -c '… $(date +%Y%m%d-%H%M%S) …'` (systemd specifiers don't expand strftime; nightly runs now produce distinct files).
- psql call sites switched from `text=True` to bytes mode for consistency with pg_dump fix; stderr decoded with `errors='replace'` for human-readable errors.
- `tests/test_writer_neo4j_stub_profile.py`: module-level `pytestmark = pytest.mark.neo4j` per CLAUDE.md convention; pure-unit OWL era guard test moved to `tests/test_parser_js.py`.
- `_version.py` deduplication (importlib.metadata).
- m9_009 migration symmetric backfill (also resets FALSE for users without active TOTP).
- Neo4j docker-exec fallback (parallel to Postgres helper).
- `src/web_ui/middleware.py` module docstring updated with `/api/health` in exempt-paths list.

#### Tests
- 11 new tests across 4 new files (writer stub profile, MFA sync, backup CLI docker, /api/health) + Neo4j docker fallback tests (post-followup).

#### Sanitization
- Initial commit history had host-specific paths (`/home/<user>/...`) and prod state in PR body; force-pushed to clean 1-commit branch using canonical `/opt/odoo-semantic-mcp` + `User=odoo-semantic` placeholders matching existing `docs/deploy/odoo-semantic-mcp.service`. Memory: `feedback_public_repo_sanitize.md`.

### M9 Coverage Fill batch (PR #120)

7 WIs landed: CSS/SCSS parser, v8 era1 field gap fix, pattern backfill, lint/CLI curation, deferred items absorption.

#### Added
- CSS/SCSS indexing: new `parser_css.py` + `parser_scss.py` with tree-sitter-css backend (regex fallback). Creates `:Stylesheet` Neo4j nodes (composite key `(file_path, module, odoo_version)`) + `:DEFINED_IN` + `:IMPORTS` edges. Pgvector chunk_types `css`/`scss`. (WI-A1, ADR-0025)
- PatternExample catalogue v9-v15: 30 curated patterns from real Odoo sources (`patterns.json` 83→113). (WI-A3)
- LintRule static curation v8-v19: 12 `spec_data/lint_rules_X.json` populated with ~270 rules + schema. (WI-A4)
- CLIFlag static curation v8-v19: 12 `spec_data/cli_flags_X.json` populated with ~880 flags + schema + cross-version deprecation tracking. (WI-A5)

#### Fixed
- v8 era1 `_columns` extraction: string-aware brace scan no longer truncates blocks at `{` inside string literals. `FieldInfo.source_definition` now populated for era1. (WI-A2)

#### Notes
- Post-deploy ops B1-B11 (CoreSymbol/LintRule/CLI ingestion runs, OBS-1 reindex, additional profile registration, full reindex for CSS/SCSS embeddings) tracked in the post-deploy ops plan.
- WI-A7 (deferred items absorption into TASKS.md M10/M10.5/M11 + ADR follow-up sections) pending Opus dispatch.

### Pre-launch checklist signoff (PR #121, docs only)

#### Changed
- `docs/deploy/pre-launch-checklist.md` items §4.1, §5.1, §8.6, §10.5 `/api/health` flipped to `[x]` post PR #119 deploy. §4.2, §5.2 marked `[~]` partial with followup references. §11 sign-off table filled (9 of 11 sections `[x]`).
- Known followups appended: #12 OWLComp v14 anachronism (239 stubs from JSPatch era3 in pre-v14 modules — read-side era guard already protects user output), #13 Neo4j online backup (Cypher export OR Enterprise backup cmd), #14 logrotate `/var/log` perms (pre-existing stanza), #15 §6 tools 15-21 prod smoke (deferred next session).

### Post-deploy hotfixes (2026-05-18)

#### PR #124 — `[FIX] indexer: init_pool before job_store in seed_patterns CLI`
- `src/indexer/seed_patterns.py` now calls `init_pool(dsn, ...)` before resolving `_get_job_store()`. Previous ordering raised `PostgreSQL pool is not initialized` when invoking `python -m src.indexer.seed_patterns --force`, blocking the B10 PatternExample reseed step of the M9 Coverage Fill post-deploy ops sequence.

#### PR #125 — `[FIX] indexer: coalesce CLIFlag command_name null → "server"`
- `src/indexer/parser_cli.py::_load_static_cli_flags` coerces `command_name` `None` → `"server"`, matching the live parser default for `odoo-bin server` flags.
- M9 Coverage Fill curated `cli_flags_*.json` files (12 versions × ~70-88 flags each) declared `command_name: null` for global flags like `--config`, `--init`, `--update`. Neo4j 5.x rejects null property values in MERGE identity keys (`Cannot merge ... null property value for 'command_name'`), aborting every `index-core` invocation before any CLIFlag node was written.
- Regression test covers explicit null, explicit "server", and missing key.

### Documentation

- Closed 4 de-facto-done backlog items in TASKS.md: M11 pattern catalogue target met (113 patterns), lint_json_response.sh advisory clean (0 violations), Reseed Patterns Web UI button verified wired end-to-end, M7.5-P2-SEED production seeding completed in B10 ops phase.
- Deduplicated 9 redundant TASKS.md backlog entries (NAMEGET, v8 era1 CLI, VN translation, pricing, nonce CSP) — each item now lives in exactly one canonical milestone location.
- Split Milestone 10 into M10A (Tool Surface Expansion) + M10B (Billing Wow Core) + M10C (Polish + Observability) for clearer scope.

### Production state at go-live cut (2026-05-18)

- Production HEAD: PR #119 / commit `3f081b9` deployed 2026-05-17 (PR #120 + #121 not yet deployed to prod).
- Neo4j: 0 NULL profile nodes (down from 5,988 pre-cleanup); 0 pre-v14 OWLComp anachronisms among NULL-profile set; 239 `__unresolved__` v8-v13 OWLComp stubs remain (have profile set; tracked as followup #12).
- Backup automation: systemd nightly timer scheduled 03:00:00; first manual run produced 2.55 GB postgres bundle (Neo4j component skipped — followup #13).
- Webui crash sim: passed (SIGKILL → 5s auto-restart).
- Embeddings: 528,577 across all profiles (unchanged from pre-deploy; `--no-embed` verify pass did not touch pgvector).

### M9 RBAC + Key-Ownership Bug Fix (PR #<TBD>)

6 WIs orchestrated (5 code, 1 docs). Root cause: `request.session.get("is_admin")` returned False because login never wrote that field; all 5 legacy API keys had `user_id IS NULL` → admin saw empty list. Additionally closes a security hole (unauthenticated users could not deactivate keys, but any authenticated user could deactivate any key by ID without ownership check) and completes M9 §3.4 admin user management.

#### Fixed
- **API key list filter restored for admins** — new `is_admin_session(request)` helper in `src/web_ui/auth.py` DB-sources `is_admin` per request instead of reading absent session field. Clarifies ADR-0011 rule 6 and prevents regression.
- **API key deactivate endpoint now enforces ownership** — `PATCH /api/api-keys/{id}/deactivate` checks that requesting user owns the key OR is an admin (HTTP 403 if neither). Closes M9 security gap.

#### Added
- **Admin promote/demote** — `PATCH /api/admin/users/{id}/admin` endpoint + UI toggle on `/admin/users` with last-admin protection (refuse demote if it leaves 0 active admins). New `set_user_admin()` AuthStore method.
- **Key→owner attribution** — `owner_username` field on `GET /api/api-keys`; Owner column + "Assign owner" banner on `/admin/api-keys` for legacy NULL-owner keys. New `PATCH /api/admin/api-keys/{id}/owner` endpoint for admin assignment. Self-service UI deactivate on `/account/api-keys`.
- **`/account/api-keys` self-service surface for non-admin users** (slim `AccountLayout`). Non-admins hitting `/admin/*` now redirect to `/account/api-keys` (via Astro middleware). New `/account/index` dashboard (read-only, shows "Profile access: VIEW" status).

#### Architecture
- `is_admin_session(request: Request) -> bool` replaces all `request.session.get("is_admin")` calls. DB-sourced, cached 5 min per existing auth cache.
- Web UI surface split: `/admin/*` for admins (full sidebar); `/account/*` for non-admins (slim sidebar).
- Last-admin protection on demote/deactivate via `set_user_admin()` and `set_user_active()` SQL logic.
- NULL-owner system keys assignable by admins interactively (modal + PATCH).

#### Tests
- 28 new backend + frontend tests (WI-1 through WI-5).

#### Fixed — post-Opus-review follow-ups (committed after PR #127 initial review)
- **browser-tests-admin admin seed**: `set_user_password(TEST_ADMIN_USERNAME, ..., is_admin=True)` — the test admin was seeded with `is_admin=False` (default), causing WI3 middleware to redirect the "admin" browser to `/account/api-keys` and all 70+ admin browser tests to time out (25-min wall clock in CI).
- **ADR-0026 doc drift**: last-admin protection status corrected 409→422 (matches `admin_users.py:285`); `/account/index` described as thin redirect not a dashboard (matches `account/index.astro`); audit action names corrected to `user.set_admin` + `api_key.assign_owner` (matches `@audit_action` decorators).
- **`is_admin_session` fail-closed**: `uid=None` now returns `False` instead of `True`. Malformed session cookie or SessionMiddleware crash no longer grants implicit admin privilege.
- **`set_user_admin` / `set_user_active` concurrent demote serialisation**: added `SELECT ... FOR UPDATE` on the target row before the admin-count check, preventing TOCTOU race where two concurrent demotes could both pass the guard and leave 0 admins.
- **`assign_key_owner_route` audit detail**: old_user_id → new_user_id transition now captured in `request.state.audit_detail` before the PATCH call, giving forensic before/after in the audit log.

#### Docs
- ADR-0026 — RBAC + key ownership (5 design decisions, 2 consequences sections, alternatives considered).
- TASKS.md Stream J (6 WIs + completion note).
- CLAUDE.md new section "Auth — is_admin Source of Truth" (1 paragraph clarifying the DB-sourced rule).
- CHANGELOG.md (this section).

### Tool UX + Architecture — M10.5 + M11 (2026-05-19)

6 waves + 8 patterns landed in a single worktree via the `feat/m10-5-m11-tool-ux-architecture` branch (33 commits over Waves A–F + F-FINAL). Plan: internal plan (archived). Research: 12 MCP design patterns evaluated, 8 adopted (archived internally). 3 new ADRs (0028/0029/0030) + ADR-0023 amended.

### Wave A — Quick Wins (M10.5)

- **Tool annotations** (WI-A1): `READONLY_TOOL_KWARGS = {"read_only_hint": True, "idempotent_hint": True}` applied to all 21 existing `@mcp.tool()` decorators. Signals to MCP hosts that no write side-effects occur. ADR-0023 §2 docstring language policy re-affirmed.
- **Next-step hints SSOT** (WI-A2): centralized into `src/mcp/hints.py` — single dict maps tool name → hint string. All 18 drill-down tools import from there; 4 CI assertions added.
- **Grammar consistency tests** (WI-A3): `tests/test_grammar_consistency.py` — 4 tests (language-policy regex, no-self-loop, truncation-disclosure, next-step-present).
- **Self-mythology docstrings** (WI-A4): `lookup_core_api` and `find_deprecated_usage` TRIGGER/PREFER/SKIP blocks updated with accurate self-description.

### Wave B — Output Envelope (M10.5)

- **Shared TreeBuilder** (WI-B1): `src/mcp/tree_builder.py` — `TreeBuilder` class with `add_branch`, `add_sublist`, `add_next` methods. `_resolve_model` and `_list_fields` migrated as PoC.
- **Pydantic DTOs** (WI-B2): `src/mcp/dto.py` — 6 `*Ref` + 7 `*Output` Pydantic models. `ModelRef`, `FieldRef`, `MethodRef`, `ViewRef`, `ModuleRef`, `PatternRef`; `ModelOutput`, `FieldOutput`, etc.
- **Dual-channel ToolResult** (WI-B3): 7 priority tools (`resolve_model`, `resolve_field`, `resolve_method`, `resolve_view`, `describe_module`, `list_fields`, `list_methods`) return `{"content": tree_text, "structuredContent": dto.model_dump()}`. AI clients that support `structuredContent` get machine-parseable data; others fall back to tree text.
- **Dual-channel tests** (WI-B4): `tests/test_dual_channel_envelope.py` — 8 tests asserting both channels non-empty + DTO schema round-trips.

### Wave C — Drill-down Cohesion (M10.5)

- **Opaque ref IDs** (WI-C1/C2/C3): `src/mcp/refs.py` — per-call ref minter with API-key tenancy + 5min TTL. 6 `_list_*` tools emit `[ref=fN]` row tokens; 4 `_resolve_*` tools accept `target=<ref>` OR canonical `model+field+version` — backward compatible. Pagination: `start_index: int = 0` added to all 6 list tools.
- **Ref drilldown tests** (WI-C4): `tests/test_drilldown_refs.py` — 8 tests (ref lifecycle, cross-tenant isolation, ref→resolve round-trip).

### Wave D — Discriminator Consolidation (M11)

- **3 superset tools** (WI-D1): `model_inspect(target, odoo_version, kind)`, `module_inspect(target, odoo_version, kind)`, `entity_lookup(target, odoo_version)` implemented in `src/mcp/inspect.py`. Discriminator field in `structuredContent` signals which sub-tool was invoked.
- **10 deprecation shims** (WI-D4): `resolve_model`, `resolve_field`, `resolve_method`, `resolve_view` + 6 `list_*` tools wrapped with `DeprecationWarning` footer + ADR-0028 migration hint. `@deprecated` decorator in `src/mcp/server.py` adds `[DEPRECATED: v0.5 → v0.6]` prefix to tool description.
- **Tests** (WI-D5): `tests/test_mcp_inspect_router.py` (12 tests) + `tests/test_mcp_deprecation_shims.py` (8 tests).
- **ADR-0028** (`docs/adr/0028-discriminator-consolidation.md`): discriminator field contract, deprecation timeline (v0.5 shim → v0.6 removal), migration guide for callers.

### Wave E — Implicit Context (M11)

- **Session state migration** (WI-E1): `migrations/0005_api_key_session_state.sql` — `api_key_session_state` table with `api_key_id PK`, `active_version`, `active_profile`, `updated_at`.
- **Session module** (WI-E2): `src/mcp/session.py` — `read_session()`, `write_session()`, `normalize_version_arg()`, `resolve_version_v2()`. 60s in-process cache per `api_key_id`. 6 sentinel strings collapse to per-key active version.
- **4 session tools + resolver patches** (WI-E3): `set_active_version`, `set_active_profile`, `list_available_versions`, `list_available_profiles` registered in `server.py`. All 21 existing tool wrappers patched to call `resolve_version_v2` so sentinels work transparently.
- **Session tests** (WI-E4): `tests/test_mcp_session_state.py` — 11 tests (read/write round-trip, sentinel collapse, 60s cache, 24h TTL, concurrent tenant isolation).
- **ADR-0029** (`docs/adr/0029-implicit-session-context.md`): 6 sentinels, 3-tier resolution (explicit → session → latest-indexed), TTL policy, concurrent-tenant isolation guarantee.

### Wave F — MCP Resources (M11)

- **7 resource handlers** (WI-F1): `src/mcp/resources.py` — `register_resources(mcp_instance)` wires `@mcp.resource` for 7 `odoo://` URI templates. LRU cache 1000/300s. Cache key formed from **resolved** version (not raw sentinel) — prevents tenant leakage when two API keys with different active versions read `odoo://auto/model/X`.
- **Top-100 popular models** (WI-F2): `src/mcp/resources_index.py` — `odoo://index/popular_models` resource returns top-100 models by field+method count across all indexed versions; cached 1h.
- **Server wiring + docstring hints** (WI-F3): `register_resources(mcp)` called at startup; 7 `_render_*` functions referenced in their respective tool docstrings as "→ available as `odoo://{version}/kind/...`".
- **Tests** (WI-F4): `tests/test_mcp_resources.py` (6 tests), `tests/test_mcp_resource_cache.py` (5 tests), `tests/test_mcp_resources_auth.py` (4 tests including tenant-leakage regression).
- **ADR-0030** (`docs/adr/0030-mcp-resources-uri-scheme.md`): URI scheme rationale, 7 kinds, MIME-native content negotiation, cache architecture, sentinel handling.

### F-FINAL gate followups

- **Pre-launch checklist** (AC-6): §6 updated to 28 tools, §6.5 added (7 MCP Resources sign-off table).
- **ADR-0023 pagination amendment** (AC-7): `start_index` parameter contract, continuation hint grammar (plain text, not `<error>` tag), `[ref=fN]` row token alignment.
- **README + CHANGELOG** (AC-8): MCP section updated to 28 tools + 7 Resources table; this entry.
- **Tenant leakage fix** (latent bug): All 7 resource handlers now resolve version sentinel before forming cache key; regression test `test_two_keys_different_active_versions_get_their_own_bodies` added to `tests/test_mcp_resources_auth.py`.

---

## [0.4.1] — 2026-05-16 — M9 follow-up: Web UI parity for repo & profile management

5 WIs merged via PR #116.

### Added (M9 follow-up: Web UI parity)

- `PATCH /api/repos/repos/{id}` — edit URL/branch/ssh_key_id/local_path qua Web UI; preserves `head_sha` (incremental indexer compatible). ADR-0024.
- `PATCH /api/repos/profiles/{id}` — edit name/version/description; rejects `name`/`version` change on indexed profiles (HTTP 409 `ProfileIndexedError`); enforces ancestor + descendant version-match invariant (HTTP 422). ADR-0024.
- Admin UI: Edit Repo form, Edit Profile form, profile hierarchy tree view (toggle flat/tree, localStorage persist).
- RepoTable surfaces `clone_error_msg`, `error_msg`, `last_indexed_at` columns.
- Index + Index-All buttons: `--full` checkbox (expose ADR-0007 cleanup flag).
- Audit log captures before/after snapshots for PATCH mutations (ADR-0021 extension).

### Fixed

- TOCTOU race in `update_repo` UNIQUE check — catch `psycopg2.errors.UniqueViolation` → HTTP 409 instead of 500.
- ProfileTree.astro testid clash with flat list (namespaced `profile-tree-*`).
- ProfileTree.astro client-side DOM build → SSR template (Astro convention parity).

### Tests

- +9 backend tests for PATCH endpoints (empty body, single field, indexed guard, ancestor/descendant version match, concurrent UniqueViolation).
- +5 browser tests for tree view toggle and localStorage persistence.

---

## [0.4.0] — 2026-05-15 — M9 "Auth Wow" + M8 cleanup + comprehensive security hardening

19 worktrees merged via 9-phase orchestration. PR #100.

### Added — Auth Wow features

- **OAuth (Google + GitHub)** via `arctic` + `oslo` in Astro SSR. State + PKCE CSRF protection. Account linking on verified email. ADR-0017.
- **Public signup** (`/signup`) with email verification (256-bit token, 24h TTL, single-use), hCaptcha, 3/hour resend rate-limit, HTML-escaped email templates.
- **MFA TOTP** enrollment via `pyotp` with Fernet-encrypted secrets + 10 HMAC-hashed backup codes. Admin user enforced after 7-day grace. ADR-0022.
- **Multi-user admin** (`/admin/users`) — `is_admin` gating, deactivate (revokes sessions), reactivate, reset-password-link (1h TTL token).
- **Tenant API keys** — `user_id` FK scoping; users see only their own keys, admin sees all. `expires_at` filter.
- **Backup CLI bundle** (`.tar.gz`: postgres.sql + neo4j.dump + fernet.enc passphrase-encrypted + manifest.json) + Web UI trigger with SSE log stream. ADR-0018.
- **Restore upload** (`/api/operations/restore`) with full OWASP 10-item checklist: size, content-type, extension, `tarfile.extractall(filter='data')`, disk space, SHA-256 audit, maintenance mode 503, pre-restore safety backup, admin + fresh-MFA (5 min). ADR-0019.
- **Admin audit log** (`admin_audit_log` table) + `@audit_action` decorator + `audit_cli` context manager. 18+ routes covered. ADR-0021.

### Added — Security hardening (30+ findings closed)

- **F1**: Login dummy-hash unconditional bcrypt verify (timing oracle fix — closes username enumeration).
- **F2**: Postgres-backed `login_attempts` rate-limit (multi-worker safe, survives restart).
- **F3**: `TRUSTED_PROXY_CIDRS` env allowlist for `X-Forwarded-For` parsing (prevents IP spoofing).
- **F5**: OAuth `state` + PKCE mandatory.
- **F6**: CSP + Permissions-Policy headers in nginx + Caddyfile parity.
- **F7**: Server-side session store (`active_sessions` table) — instant revoke on logout + session ID rotation on login.
- **F8**: API key hash HMAC-SHA256 (was SHA-256 plain) + 30-day SHA-256 fallback for legacy keys (deadline 2026-06-15).
- **F12**: FERNET startup fail-fast in production if key unset.
- **F13**: `--old-key-env` / `--new-key-env` for `rotate-fernet` (eliminates `/proc/<pid>/cmdline` leak). Atomic rotation with transaction rollback. ADR-0020.
- **F15**: `WEBUI_SECURE_COOKIE` opt-out (`!= "0"` instead of `== "1"`).
- **F20**: `conftest._bypass_webui_auth_for_legacy_tests` now excludes both `test_web_ui_auth.py` AND `test_web_ui_browser.py` (was silent auth bypass).

### Added — DB schema

- 8 new yoyo migrations: `m9_001_oauth_columns`, `m9_002_api_keys_user_fk`, `m9_003_admin_audit_log`, `m9_004_login_attempts`, `m9_005_active_sessions`, `m9_006_email_verifications`, `m9_007_totp_secrets`, `m9_008_key_rotation_log`. `9001_m9_user_mgmt.sql` harmonized as canonical schema.

### Added — UI

- `/admin/users` (list + deactivate + reactivate + reset password).
- `/admin/security` (TOTP enrollment + backup codes).
- `/signup`, `/verify-email`, `/reset-password` (public, prerender=false).
- `/admin/operations` extended: Backup section with SSE log, Restore section with file upload + safety backup display, Migrations read-only display (yoyo `_yoyo_migrations` table), FERNET rotation CLI placeholder.
- `/admin/repos` extended: per-profile parent dropdown (handles 404/422 typed errors from W-RC), "Clone all pending" button + JobStatus wiring, RepoTable SSH key dropdown JS toggle by URL pattern (`git@` → show, `https://` → hide).
- Login page: OAuth "Sign in with Google/GitHub" buttons + MFA step section.

### Added — CLI

- `python -m src.manager` new subcommands: `delete-profile <name>`, `delete-repo <id|url>`, `delete-webui-user <username>`, `list-webui-users`. All deletes require `--yes` or interactive `YES` confirm + write audit log.
- `create-webui-user --admin` flag (bootstraps admin user post-M9 schema where `is_admin DEFAULT FALSE`).

### Added — REST polish

- `POST /api/repos/profiles/{id}/clone-all` returns 404 for nonexistent profile (was 200 "no pending repos").
- `PATCH /api/repos/profiles/{id}/parent` distinguishes 404 (not found) vs 422 (cycle / version mismatch) via typed exceptions (`ProfileNotFoundError`, `ProfileCycleError`, `ProfileVersionMismatchError` in `src/db/exceptions.py`).
- `GET /api/admin/migrations` lists applied yoyo migrations (read-only, admin-gated).

### Added — CI / DX

- Bump `actions/setup-node@v4 → v5`, `pnpm/action-setup@v4 → v5`, `actions/checkout@v4 → v5` (pre-empts GitHub forced Node 24 upgrade — deadline 2026-06-02).
- Replace `python -m jsonschema` with `check-jsonschema` CLI (eliminates DeprecationWarning).
- Add `actionlint` job via `rhysd/actionlint@v1`.
- Top-level `permissions: contents: read` on all workflows (anti-pattern fix).
- `.github/dependabot.yml` for weekly GitHub Actions updates.
- 2 advisory lint scripts: `lint_json_response.sh` (catches `JSONResponse(dict)` missing `_json_safe`), `lint_fetch_content_type.sh` (catches `fetch()` POST/PATCH/DELETE missing `Content-Type` header). Wired into `make lint` as `lint-shell-advisory` (warn-only — 127 legacy JSONResponse violations tracked in backlog for dedicated cleanup PR; lint_fetch_content_type 0 violations).
- New ADRs: 0017 (OAuth), 0018 (backup contract), 0019 (restore upload security), 0020 (FERNET key delivery), 0021 (admin audit log), 0022 (MFA TOTP).

### Changed — Test debt

- Deleted 8 MIGRATED tombstone test files (`test_web_ui_*_browser.py` — coverage moved to `tests/browser/admin/test_repos.py` in M8 W7).
- Fixed httpx per-request cookies + Neo4j session close deprecation warnings (2 of 3 fixed; remaining 1 is documented upstream).
- 656 unit tests + 360 postgres integration tests + 68 neo4j tests pass.

### Operational

- Production runbook `docs/deploy/m9-postmerge-ops.md`: 99.0 test artifact cleanup, index-core v9-v19 re-run, seed-patterns, admin bootstrap, audit log verification, daily cleanup cron (login_attempts, email_verifications, active_sessions).

### Fixed

- `[FIX] indexer: replace urllib with httpx for true wall-clock timeout, fix indexer freeze when embed backend slow/silent`

### Security

- **`site/`: bump `astro` 5.x → 6.x and `@astrojs/node` 9.x → 10.x.** Closes 5 dependabot alerts (CVE-2026-42570 / 45028 / 41067 / 41322 / 29772). Major bump required — Astro 5.x and @astrojs/node 9.x are EOL with no CVE backports.
  - `devalue` pinned to `^5.8.1` via `pnpm-workspace.yaml` `overrides` (transitive — astro 6 still pulls 5.8.0 by default).
  - **Deploy upgrade required:** Node.js ≥ 22.12.0 (was 20+), pnpm ≥ 10 (was 9+). `pnpm-workspace.yaml` now uses `allowBuilds:` + `overrides:` fields (pnpm 10+ format).
  - CI bumped: Node 20 → 22, pnpm 9 → 10 in `.github/workflows/ci.yml`.

## [0.3.0] — 2026-05-14 — M8 "Public Wow"

### Breaking Changes

- **Web UI rewritten as Astro SSR (port 4321 default).** FastAPI dropped all Jinja2 templates and now returns JSON only (port 8003).
  - Deployers must add `odoo-semantic-astro.service` (systemd unit provided at `docs/deploy/odoo-semantic-astro.service`) and run `pnpm build` in `site/` before starting.
  - Nginx config: use `docs/deploy/nginx-m8.conf` — routes `/api/*` → 8003, `/admin/*` + `/` → 4321, `/mcp` → 8002.
  - Direct browser requests to `/api/*` now return `Content-Type: application/json` — no HTML pages served from FastAPI.

### Added

- **Astro 5.x SSR server** (`output: 'server'`, Tailwind CSS, pnpm) in `site/`
- **6 admin pages** SSR-rendered by Astro: login, dashboard, repos, api-keys, ssh-keys, operations
- **AdminLayout** Astro component + Astro middleware session auth (`GET /api/auth/verify` → 401 → redirect `/admin/login`)
- **Landing page** with React Flow `GraphAnimation` island + cinematic 5-frame hero reveal; baked graph snapshot (`site/public/graph-snapshot.json` from `scripts/dump_graph_snippet.py`)
- **Public install page** at `/install/` — Astro SSR, API-key onboarding flow
- **Pricing placeholder page** at `/pricing/` — teaser for M9 SaaS tiers
- **68 browser tests** (Playwright) split across `tests/browser/admin/` (auth-gated flows) + `tests/browser/public/` (landing + install page); 2 parallel CI jobs (`browser-admin`, `browser-public`)
- **ADR-0014** Astro unified UI architecture decision
- **ADR-0015** FastAPI pure JSON API policy
- **ADR-0016** Profile hierarchy + Neo4j Option Y isolation (`parent_profile_id` FK, ancestor array, cycle-free validation) — renumbered from draft 0014 to avoid clash with Astro ADR
- **`_json_safe` helper** (`src/web_ui/utils.py`) for safe `datetime` → ISO string conversion in `JSONResponse` — prevents 500 errors on datetime-bearing objects
- **`/api/jobs/{id}/status` endpoint** extracted to dedicated jobs router (`src/web_ui/routers/jobs.py`)
- **CI Node 20** setup via `actions/setup-node@v4` + `pnpm/action-setup@v3`; `pnpm run check` (TypeScript + Astro type-check) added as required CI gate
- **Auto-seed 26 master data profiles** via `python -m src.db.migrate`: Odoo CE v8–v19, Standard Viindoo v8–v19, Viindoo Internal v17/v18 (48 repos total, `clone_status='manual'`)
- **CLI `seed-master-data`**: idempotent re-seed with `--profiles-only` / `--reset` flags
- **Upgrade runbook** `docs/deploy/master-data-upgrade.md`

### Removed

- All Jinja2 templates (`src/web_ui/templates/*.html`)
- `jinja2` dependency from `pyproject.toml`
- Direct HTML rendering from any FastAPI route

### Fixed (during M8)

- **Astro 5.x `checkOrigin` security:** all mutation fetches in Astro pages now send `Content-Type: application/json` (Astro 5 rejects requests without this header for CSRF protection)
- **Session datetime serialization 500** in `/api/dashboard/stats` and SSH key listing — root cause: `datetime` objects not JSON-serializable in `JSONResponse`; fixed with `_json_safe` wrapper
- **Logout endpoint missing** — `POST /api/auth/logout` added; Astro logout page wired correctly

## [0.2.0] — 2026-05-12

### M7.5 "Persona Wow"

**Track 1 — TRIGGER/PREFER/SKIP docstrings**
- Rewrote all 14 MCP tool docstrings with structured routing blocks (`TRIGGER when:`, `PREFER over:`, `SKIP when:`) so AI clients auto-pick the right tool from natural-language utterances (EN + VN)
- Added `tests/test_mcp_tool_descriptions.py` — enforces all 14 tools have TRIGGER/PREFER/SKIP and descriptions ≤ 1500 chars
- Extended `tests/test_smoke_e2e_mcp_http.py` with stub coverage for 11 previously uncovered tools

**Track 2 — Claude Code plugin package**
- New `dist/odoo-semantic-plugin/` — installable Claude Code plugin with:
  - 11 persona SKILL.md files: CEO (risk-overview, customization-inventory), Developer (override-finder, deprecation-audit, version-diff), Consultant (feature-check, gap-analysis), Marketer (feature-highlights, addon-diff), Sales (capability-proof, objection-handler)
  - 2 sub-agent files: `odoo-router.md` (Haiku classifier) + `odoo-upgrade-planner.md` (Sonnet orchestrator)
  - `/odoo-semantic:connect` slash command for interactive API-key setup
  - `.mcp.json` template with `${ODOO_SEMANTIC_API_KEY}` env interpolation
- New `dist/marketplaces/viindoo/marketplace.json` for self-host distribution
- Added `tests/test_skill_disambiguation.py` — 31/31 parametrized routing accuracy tests (100%)

**Track 3 — Cross-vendor adapters + persona docs**
- New `dist/gemini-gem-instructions.md` — Gemini Gem system instructions with full tool routing for all 14 tools + 5 persona modes
- New `dist/openai-gpt-instructions.md` — Custom GPT instructions with routing rules + OpenAPI Action schema
- New `dist/cursor-rules.md` — Cursor `.cursorrules` with file-type-based auto-triggers for Odoo files
- New `docs/personas/{ceo,dev,consultant,marketer,sales}.md` — 5 EN persona onboarding guides with sample prompts and tool workflows
- Updated `README.md` — added Persona Guides section with cross-vendor adapter links

**Track 4 — Architecture & checklist**
- New `docs/adr/0012-persona-skill-architecture.md` — ADR for TRIGGER protocol + persona skill approach + rejected alternatives
- Extended `docs/deploy/pre-launch-checklist.md` — 11 persona skill sign-off rows in §6

## [0.1.0] — 2026-05-11

- M1–M7 Complete: resolve_model, resolve_field, resolve_method, resolve_view, find_examples, impact_analysis, lookup_core_api, api_version_diff, find_deprecated_usage, lint_check, cli_help, suggest_pattern, check_module_exists, find_override_point
- API key auth + Web UI admin (M5)
- SSH auto-clone, incremental indexer, cross-profile parallel indexing (M6)
- Qualified-name AST scope resolver, yoyo-migrations, Web UI session auth, nightly recall benchmark, go-live docs (M7)
