-- migrations/0010_indexer_jobs_attention.sql
-- indexer_jobs.status accepts 'attention': the index run finished and its data
-- is written, but its module lifecycle needs an operator (the CLI's exit 3,
-- ADR-0056). error_msg then holds what needs attention.
--
-- Cost: a brief ACCESS EXCLUSIVE lock and a scan of indexer_jobs (one row per
-- Web UI job) to validate the constraint. No grant change: only the owner DSN
-- reads or writes the table.
--
-- Until this migration is applied, a run that ends this way cannot record its
-- status (one WARNING in the job log) and the next sweep marks the job 'error':
-- apply it before the services restart on the new code, as every migration.
--
-- IDEMPOTENT: the constraint is dropped if it exists, then added.
--
-- Rollback: 0010_indexer_jobs_attention.rollback.sql.

-- Lock guard: see 0004_indexer_jobs_proc_identity.sql. Fails fast behind an
-- idle-in-transaction lock holder with nothing applied; re-run migrate then.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE indexer_jobs DROP CONSTRAINT IF EXISTS indexer_jobs_status_check;
ALTER TABLE indexer_jobs ADD CONSTRAINT indexer_jobs_status_check
    CHECK (status IN ('queued', 'running', 'done', 'attention', 'error'));
