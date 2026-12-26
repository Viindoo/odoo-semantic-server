-- migrations/0009_timestamps_with_zone.sql
-- Every stored time is an instant: the zone-less TIMESTAMP columns of
-- 0001_initial.sql become TIMESTAMPTZ. A zone-less value reaches the browser
-- without an offset and is read there as local time, so it shows shifted by the
-- distance between the server's and the viewer's time zone.
--
--   api_keys.created_at, api_keys.last_used_at    profiles.created_at
--   repos.last_indexed_at, repos.created_at       ssh_key_pairs.created_at
--   usage_log.called_at                           webui_users.created_at
--   embeddings.indexed_at (only when pgvector, hence the table, is there)
--
-- Existing rows: every writer of these columns is NOW() (a column default or
-- the UPDATE itself), which PostgreSQL stored as local time of the writing
-- session's TimeZone, the server default. The plain type change reads them back
-- in this session's TimeZone, the same default, so each row keeps its instant.
-- Do not set PGTZ (or a TimeZone in the DSN) for the migrate command.
--
-- Cost: ACCESS EXCLUSIVE on the eight tables until commit. With a UTC server
-- (the postgres image's default) no table is rewritten and only
-- idx_usage_log_called_at is rebuilt, so the time depends on the size of
-- usage_log alone (about a second per million rows). With another server zone
-- PostgreSQL rewrites the tables, embeddings with its vector index included:
-- raise statement_timeout below and plan a maintenance window there.
--
-- Not converted: yoyo's own tables (_yoyo_migration, _yoyo_log, _yoyo_version,
-- yoyo_lock); yoyo creates them and writes naive UTC.
--
-- Grants / RLS: unchanged, a type change keeps both.
--
-- IDEMPOTENT: changing TIMESTAMPTZ to TIMESTAMPTZ does nothing.
--
-- Rollback: 0009_timestamps_with_zone.rollback.sql.

-- Lock guard: ALTER TABLE needs ACCESS EXCLUSIVE. Behind an idle-in-transaction
-- connection that holds even ACCESS SHARE on a table it would wait forever and
-- queue every later query on the table behind it (the services are live while
-- migrate runs). SET LOCAL scopes both limits to this migration's transaction:
-- it fails fast with "canceling statement due to lock timeout" and nothing
-- applied - re-run python -m src.db.migrate once the holder is gone.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '300s';

ALTER TABLE api_keys
    ALTER COLUMN created_at   TYPE TIMESTAMPTZ,
    ALTER COLUMN last_used_at TYPE TIMESTAMPTZ;
ALTER TABLE profiles      ALTER COLUMN created_at TYPE TIMESTAMPTZ;
ALTER TABLE repos
    ALTER COLUMN last_indexed_at TYPE TIMESTAMPTZ,
    ALTER COLUMN created_at      TYPE TIMESTAMPTZ;
ALTER TABLE ssh_key_pairs ALTER COLUMN created_at TYPE TIMESTAMPTZ;
ALTER TABLE usage_log     ALTER COLUMN called_at  TYPE TIMESTAMPTZ;
ALTER TABLE webui_users   ALTER COLUMN created_at TYPE TIMESTAMPTZ;
ALTER TABLE IF EXISTS embeddings ALTER COLUMN indexed_at TYPE TIMESTAMPTZ;
