from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import os
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _local(relative: str) -> str:
    return str(PROJECT_ROOT / relative)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/roman_urdu_rag"
    sync_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/roman_urdu_rag"
    chunks_path: str = Field(default_factory=lambda: _local("data/source/talking_to_men_rag/rag/chunks.jsonl"))
    book_metadata_path: str = Field(default_factory=lambda: _local("data/source/talking_to_men_rag/metadata/book.json"))
    quality_report_path: str = Field(default_factory=lambda: _local("data/source/talking_to_men_rag/metadata/quality_report.json"))
    sections_metadata_path: str = Field(default_factory=lambda: _local("data/source/talking_to_men_rag/metadata/sections.json"))
    profiles_path: str = Field(default_factory=lambda: _local("data/config/profiles.yaml"))
    glossary_path: str = Field(default_factory=lambda: _local("data/config/roman_urdu_glossary.yaml"))
    roman_urdu_lexicon_path: str = Field(default_factory=lambda: _local("data/config/roman_urdu_lexicon.txt"))
    models_config_path: str = Field(default_factory=lambda: _local("models.yaml"))
    prompt_version: str = "author-persona-v1.0"
    debug: bool = False
    app_timezone: str = "UTC"
    enable_dense_retrieval: bool = False
    embedding_litellm_model: str | None = None
    embedding_api_key: str | None = None
    embedding_api_base: str | None = None
    api_base_url: str = "http://localhost:8000"
    cloud_mode: bool = Field(default_factory=lambda: os.getenv("VERCEL") == "1")
    auto_initialize: bool = True
    auth_enabled: bool = True
    owner_password_hash: str = ""
    session_secret: str = ""
    workflow_api_token: str = ""
    workflow_writes_enabled: bool = False
    session_hours: int = Field(default=12, ge=1, le=48)
    db_pool_mode: str = "transaction"
    db_ssl: bool = False
    db_ssl_mode: Literal["require", "verify-full"] = "verify-full"
    db_ssl_root_cert: str | None = Field(default_factory=lambda: _local("app/certs/supabase-ca-2021.crt"))
    free_only_mode: bool = True
    embedding_free_tier: bool = False
    max_output_tokens: int = Field(default=5000, ge=256, le=12000)
    daily_generation_limit: int = Field(default=20, ge=0, le=200)

    @property
    def auth_required(self) -> bool:
        return self.cloud_mode or self.auth_enabled

    @property
    def should_initialize(self) -> bool:
        return self.auto_initialize and not self.cloud_mode

    @field_validator(
        "chunks_path", "book_metadata_path", "quality_report_path", "sections_metadata_path",
        "profiles_path", "glossary_path", "roman_urdu_lexicon_path", "models_config_path",
        mode="after",
    )
    @classmethod
    def resolve_container_path_locally(cls, value: str) -> str:
        path = Path(value)
        if value.startswith("/app/") and not Path("/app").exists():
            return str(PROJECT_ROOT / value.removeprefix("/app/"))
        return str(path)


@lru_cache
def get_settings() -> Settings:
    return Settings()
