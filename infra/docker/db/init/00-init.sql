-- SupportIQ database bootstrap.
-- Runs automatically on first container start via /docker-entrypoint-initdb.d.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id            VARCHAR(36) PRIMARY KEY,
    filename      VARCHAR(255) NOT NULL,
    title         VARCHAR(255) NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'ready',
    error_message VARCHAR(500),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id           VARCHAR(36) PRIMARY KEY,
    document_id  VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    content      TEXT NOT NULL,
    page_number  INTEGER NOT NULL DEFAULT 0,
    embedding    vector(768) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding
    ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- Seed data: sample support documents (chunks are populated by Phase 1 ingestion).
INSERT INTO documents (id, filename, title) VALUES
    ('00000000-0000-0000-0000-000000000001', 'refund-policy.pdf', 'Refund Policy'),
    ('00000000-0000-0000-0000-000000000002', 'shipping-policy.pdf', 'Shipping Policy')
ON CONFLICT (id) DO NOTHING;