from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import cases, chat, conversations, documents, evaluations, provider, traces
from app.auth import require_api_key
from app.config import get_settings
from app.db import engine
from app.logging_conf import RequestLoggingMiddleware, configure_logging

settings = get_settings()
configure_logging(settings.environment)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI customer support platform with RAG, tools, and evaluation.",
)

app.add_middleware(RequestLoggingMiddleware)

api_guard = [Depends(require_api_key)]
app.include_router(chat.router, dependencies=api_guard)
app.include_router(documents.router, dependencies=api_guard)
app.include_router(conversations.router, dependencies=api_guard)
app.include_router(cases.router, dependencies=api_guard)
app.include_router(traces.router, dependencies=api_guard)
app.include_router(evaluations.router, dependencies=api_guard)
app.include_router(provider.router, dependencies=api_guard)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "auth_required": bool(settings.api_key)}


@app.get("/health/db")
async def health_db() -> dict:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:  # noqa: BLE001 - report degraded health for any DB failure
        return {"status": "degraded", "database": "unreachable"}


frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
if frontend_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
