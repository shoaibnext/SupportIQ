"""Application logging configuration and request logging middleware."""

from __future__ import annotations

import json
import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


def configure_logging(environment: str, log_level: str | None = None) -> None:
    """Configure root logging. Defaults to INFO (DEBUG in development)."""
    level = (log_level or ("DEBUG" if environment == "development" else "INFO")).upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log every request as a structured JSON line (method, path, status, ms)."""

    def __init__(self, app) -> None:
        super().__init__(app)
        self._logger = logging.getLogger("supportiq.access")

    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            self._logger.exception(
                json.dumps(
                    {
                        "event": "request_error",
                        "method": request.method,
                        "path": request.url.path,
                    }
                )
            )
            raise
        duration_ms = int((time.perf_counter() - start) * 1000)
        self._logger.info(
            json.dumps(
                {
                    "event": "request",
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                }
            )
        )
        return response
