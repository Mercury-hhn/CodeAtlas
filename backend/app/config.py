from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CODEATLAS_",
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = PROJECT_ROOT / "data"
    db_path: Path | None = None
    max_file_bytes: int = 1_048_576  # 1 MB per PRD FR-01
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    # Optional OpenAI-compatible LLM config
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 25.0

    @property
    def resolved_db_path(self) -> Path:
        if self.db_path is not None:
            return Path(self.db_path)
        return self.data_dir / "codeatlas.db"

    @property
    def effective_llm_api_key(self) -> str | None:
        return self.llm_api_key or os.getenv("OPENAI_API_KEY") or None

    @property
    def effective_llm_base_url(self) -> str | None:
        return self.llm_base_url or os.getenv("OPENAI_BASE_URL") or None


settings = Settings()
