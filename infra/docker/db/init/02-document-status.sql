-- Async ingestion: document lifecycle status.
-- Apply with: psql -U supportiq -d supportiq -h localhost -f infra/docker/db/init/02-document-status.sql

ALTER TABLE documents ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'ready';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS error_message VARCHAR(500);