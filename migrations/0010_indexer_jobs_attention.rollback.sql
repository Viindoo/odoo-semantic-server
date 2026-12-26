-- migrations/0010_indexer_jobs_attention.rollback.sql
-- Rollback of 0010_indexer_jobs_attention.sql: 'attention' jobs become 'done'
-- (their data was indexed); error_msg keeps what needed attention. Run it
-- together with a rollback of the code that writes the status.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE indexer_jobs DROP CONSTRAINT IF EXISTS indexer_jobs_status_check;
UPDATE indexer_jobs SET status = 'done' WHERE status = 'attention';
ALTER TABLE indexer_jobs ADD CONSTRAINT indexer_jobs_status_check
    CHECK (status IN ('queued', 'running', 'done', 'error'));
