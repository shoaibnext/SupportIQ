from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from app.config import get_settings


def require_api_key(request: Request) -> None:
    """Guard API endpoints when an API_KEY is configured.

    Accepts the key via `Authorization: Bearer <key>` or `X-API-Key: <key>`.
    When no API_KEY is set, access is unrestricted (dev default).
    """
    settings = get_settings()
    if not settings.api_key:
        return

    header = request.headers.get("authorization", "")
    bearer = header[7:].strip() if header.lower().startswith("bearer ") else ""
    x_api_key = request.headers.get("x-api-key", "")
    supplied = bearer or x_api_key

    if not supplied or supplied != settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )


def api_key_dependency() -> Depends:
    return Depends(require_api_key)
