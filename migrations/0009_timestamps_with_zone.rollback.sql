-- migrations/0009_timestamps_with_zone.rollback.sql
-- Rollback of 0009_timestamps_with_zone.sql: the columns become zone-less again,
-- holding local time of the server's TimeZone. No instant is lost; the pages
-- show them shifted for a viewer in another zone. Same cost and lock guard as
-- the forward migration.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '300s';

ALTER TABLE IF EXISTS embeddings ALTER COLUMN indexed_at TYPE TIMESTAMP;
ALTER TABLE webui_users   ALTER COLUMN created_at TYPE TIMESTAMP;
ALTER TABLE usage_log     ALTER COLUMN called_at  TYPE TIMESTAMP;
ALTER TABLE ssh_key_pairs ALTER COLUMN created_at TYPE TIMESTAMP;
ALTER TABLE repos
    ALTER COLUMN last_indexed_at TYPE TIMESTAMP,
    ALTER COLUMN created_at      TYPE TIMESTAMP;
ALTER TABLE profiles      ALTER COLUMN created_at TYPE TIMESTAMP;
ALTER TABLE api_keys
    ALTER COLUMN created_at   TYPE TIMESTAMP,
    ALTER COLUMN last_used_at TYPE TIMESTAMP;
