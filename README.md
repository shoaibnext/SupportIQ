# SupportIQ

AI customer support platform with retrieval-augmented generation (RAG): upload
support PDFs, chat with your knowledge base, and get answers grounded in the
documents with citable sources.

## Architecture

```
frontend/   Vanilla HTML/CSS/JS chat + upload UI (served by FastAPI at /)
backend/    FastAPI application
  app/
    ai/         LLM + embedding provider abstraction (mock | gemini | ollama)
    api/        HTTP routes (chat, documents)
    ingestion/  PDF parse -> chunk -> embed -> store pipeline
    services/   DocumentRepository, Retriever (pgvector similarity search)
    models/     SQLAlchemy models (documents, document_chunks)
    evaluation/ Offline QA harness (hit rate, MRR, answer F1)
  scripts/    evaluate.py CLI
infra/      Docker DB init SQL
```

The whole LLM stack is swappable via one setting (`LLM_PROVIDER`). Providers
implement small interfaces (`LLMProvider`, `EmbeddingProvider`) so switching
Gemini <-> Ollama <-> Mock requires zero changes to services or routes.

## Prerequisites

- Python 3.12
- PostgreSQL 17 with the [pgvector](https://github.com/pgvector/pgvector)
  extension (or Docker)
- A Gemini API key for real LLM answers (optional for offline mode)

## Setup

### 1. Database

Create a database and user, then apply the schema. With a local Postgres:

```powershell
psql -U postgres -c "CREATE USER supportiq WITH PASSWORD 'supportiq';"
psql -U postgres -c "CREATE DATABASE supportiq OWNER supportiq;"
psql -U supportiq -d supportiq -h localhost -f infra/docker/db/init/00-init.sql
```

Or with Docker:

```powershell
docker compose up -d postgres
```

The init script creates the `vector` extension, the `documents` /
`document_chunks` tables (with an HNSW index on embeddings), and seeds two
sample documents.

Note: pgvector's `vector` extension is not "trusted", so a fresh database must
have the extension created by a superuser. On Docker this happens
automatically; on a local Postgres, run `CREATE EXTENSION vector` as a
superuser (or create the database with `OWNER supportiq` as shown above).

### 2. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# configure (see Configuration)
Copy-Item .env.example .env
```

### 3. Run

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open <http://localhost:8000>. The UI lets you upload a PDF and chat with it.
API docs (Swagger) are at <http://localhost:8000/docs>.

## Configuration

All settings live in `backend/.env` (see `.env.example`):

| Variable               | Default                | Description                              |
| ---------------------- | ---------------------- | ---------------------------------------- |
| `LLM_PROVIDER`         | `mock`                 | `mock` \| `gemini` \| `ollama`            |
| `GEMINI_API_KEY`       | —                      | Gemini API key                           |
| `GEMINI_MODEL`         | `gemini-3.6-flash`     | Chat model                               |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Embedding model (768-dim output)         |
| `DATABASE_URL`         | `postgresql+asyncpg://…` | Async SQLAlchemy DSN                    |
| `API_KEY`              | `""`                     | When set, all `/api/*` calls require `Authorization: Bearer <key>` |
| `OLLAMA_BASE_URL`      | `http://localhost:11434` | Ollama server                            |
| `OLLAMA_MODEL`         | `llama3.2`               | Ollama model                             |

`mock` runs the entire stack offline with no API key: the LLM echoes the
prompt and embeddings are deterministic bag-of-token vectors, so ingestion,
retrieval, and evaluation all work. Use `gemini` (or `ollama`) for real
answers.

## API

| Method | Path                              | Description                       |
| ------ | --------------------------------- | --------------------------------- |
| POST   | `/api/chat`                       | RAG chat; returns reply + sources |
| POST   | `/api/chat/stream`                | RAG chat over SSE (token streaming) |
| POST   | `/api/documents/upload`           | Ingest a PDF (async, returns 202)  |
| GET    | `/api/documents`                  | List documents                    |
| GET    | `/api/documents/{id}`             | Document metadata                 |
| GET    | `/api/documents/{id}/chunks`      | Chunks of a document              |
| DELETE | `/api/documents/{id}`             | Delete a document (cascades)      |
| POST   | `/api/conversations`              | Create a conversation             |
| GET    | `/api/conversations`              | List conversations                |
| GET    | `/api/conversations/{id}`         | Conversation with full history    |
| DELETE | `/api/conversations/{id}`         | Delete a conversation             |
| GET    | `/health`                         | Liveness                          |
| GET    | `/health/db`                      | Database connectivity             |

Chat requests accept an optional `conversation_id`; when provided, the user
message and assistant reply are persisted to that conversation. An optional
`document_ids` array scopes retrieval to only those documents (per-document
chat filtering); when omitted, all documents are searched.

When `API_KEY` is configured, every `/api/*` endpoint requires
`Authorization: Bearer <key>` (or `X-API-Key: <key>`). `/health` stays open for
uptime checks and frontend boot, and reports `auth_required` so the UI knows
whether to prompt for a key.

Document upload is asynchronous: `POST /api/documents/upload` returns `202`
immediately with status `processing`, and parsing/chunking/embedding run in a
background task. Poll `GET /api/documents/{id}` for status `ready` (or
`failed` with an error message).

### Chat request

```json
{
  "message": "How long does an approved refund take to process?",
  "history": [],
  "top_k": 5,
  "conversation_id": "…",
  "document_ids": ["…"]
}
```

### Chat response

```json
{
  "reply": "Once a refund is approved, it is normally processed within 3\u20135 business days…",
  "model": "gemini:gemini-3.6-flash",
  "provider": "GeminiProvider",
  "latency_ms": 842,
  "sources": [
    { "document_id": "…", "page_number": 1, "score": 0.63, "content": "…" }
  ]
}
```

## Testing

Tests run with `pytest` and require Postgres running with the schema applied
(the e2e tests hit the real database).

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest          # full suite
.\.venv\Scripts\python.exe -m pytest -k chunk # filter by name
```

The test environment forces `LLM_PROVIDER=mock` and `API_KEY=""` (see
`tests/conftest.py`), so tests are deterministic and never call the Gemini API.

### Linting

```powershell
ruff check backend   # lint
ruff format backend  # auto-format
```

## Continuous Integration

`.github/workflows/ci.yml` runs on every push/PR to `main`:

- **Tests** — Postgres 17 + pgvector service container, applies the schema
  migrations, runs `pytest`.
- **Lint** — `ruff check` and `ruff format --check` on `backend`.
- **Build** — builds the Docker image from `backend/Dockerfile`.

Push the repo to GitHub and the checks run automatically; the first `git init`
+ `git push` on this repo will trigger them.

## Evaluation

Ground-truth QA pairs are run through the RAG pipeline and scored for
retrieval quality (hit rate @k, MRR) and answer quality (token-overlap F1).

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\evaluate.py --top-k 5
```

Custom cases can be supplied as a JSON file of `{question, gold_answer,
gold_source}` objects via `--cases path.json`.

## Roadmap

- [x] Ingestion pipeline (PDF → chunks → embeddings)
- [x] RAG retrieval + chat with sources
- [x] Document management
- [x] Evaluation harness
- [x] Web UI (chat + upload)
- [x] Streaming chat responses (SSE)
- [x] Conversation persistence
- [x] Async ingestion for large PDFs
- [x] Markdown rendering for answers
- [x] Per-document chat filtering
- [x] API-key auth
- [x] CI (tests, lint, Docker build)