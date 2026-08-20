from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file.

    Every value can be overridden via a real environment variable.
    """

    app_name: str = "SupportIQ"
    app_version: str = "0.1.0"
    environment: str = "development"

    llm_provider: str = "mock"  # "mock" | "gemini" | "ollama"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"

    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    # When set, all /api/* endpoints require `Authorization: Bearer <api_key>`.
    api_key: str = ""

    database_url: str = "postgresql+asyncpg://supportiq:supportiq@localhost:5432/supportiq"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
