"""Runtime configuration that can change without a process restart.

The LLM and embedding providers are normally chosen from the `LLM_PROVIDER`
environment variable at startup. For the dashboard's provider switcher we allow
overriding the active provider at runtime so the UI can flip between Mock,
Local, and Gemini without redeploying.
"""

from __future__ import annotations

_provider_override: str | None = None


def get_active_provider() -> str | None:
    """Return the runtime-overridden provider name, if any."""
    return _provider_override


def set_active_provider(name: str | None) -> None:
    """Set (or clear, with ``None``) the active provider override."""
    global _provider_override
    _provider_override = name
