from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Computed, DateTime, Float, ForeignKey, Index, Integer, Numeric, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("section_order", "chunk_index"),
        Index("chunks_search_idx", "search_vector", postgresql_using="gin"),
        Index("chunks_order_idx", "section_order", "chunk_index"),
        Index("chunks_section_idx", "section_id", "chunk_index"),
        Index("chunks_chapter_idx", "chapter_number"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    book_id: Mapped[str] = mapped_column(Text, nullable=False)
    book_title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(Text)
    section_id: Mapped[str] = mapped_column(Text, nullable=False)
    section_order: Mapped[int] = mapped_column(Integer, nullable=False)
    section_type: Mapped[str | None] = mapped_column(Text)
    section_title: Mapped[str | None] = mapped_column(Text)
    display_title: Mapped[str | None] = mapped_column(Text)
    chapter_number: Mapped[int | None] = mapped_column(Integer)
    part_number: Mapped[int | None] = mapped_column(Integer)
    part_title: Mapped[str | None] = mapped_column(Text)
    part_heading_explicit: Mapped[bool | None] = mapped_column(Boolean)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    source_pages: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    word_count: Mapped[int | None] = mapped_column(Integer)
    token_count_estimate: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_file: Mapped[str | None] = mapped_column(Text)
    source_sha256: Mapped[str | None] = mapped_column(Text)
    document_path: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    previous_chunk_id: Mapped[str | None] = mapped_column(ForeignKey("chunks.id"))
    next_chunk_id: Mapped[str | None] = mapped_column(ForeignKey("chunks.id"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(embedding_text, ''))", persisted=True),
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LocalizationProfile(Base):
    __tablename__ = "localization_profiles"
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    examples: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ModelConfig(Base):
    __tablename__ = "model_configs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    config_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    litellm_model: Mapped[str] = mapped_column(Text, nullable=False, default="")
    provider: Mapped[str | None] = mapped_column(Text)
    api_key_env: Mapped[str] = mapped_column(Text, nullable=False)
    api_base_env: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, nullable=False, default="generator")
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    comparison_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    run_type: Mapped[str] = mapped_column(Text, nullable=False)
    model_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_configs.id"))
    profile_id: Mapped[str | None] = mapped_column(ForeignKey("localization_profiles.id"))
    target_section_id: Mapped[str | None] = mapped_column(Text)
    target_mode: Mapped[str] = mapped_column(Text, nullable=False, default="section")
    status: Mapped[str] = mapped_column(Text, nullable=False)
    user_instruction: Mapped[str | None] = mapped_column(Text)
    context_hash: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    output_title: Mapped[str | None] = mapped_column(Text)
    output_text: Mapped[str | None] = mapped_column(Text)
    candidate_output: Mapped[str | None] = mapped_column(Text)
    error_type: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    script_check_passed: Mapped[bool | None] = mapped_column(Boolean)
    english_ratio_passed: Mapped[bool | None] = mapped_column(Boolean)
    glossary_check_passed: Mapped[bool | None] = mapped_column(Boolean)
    structure_check_passed: Mapped[bool | None] = mapped_column(Boolean)
    reviewer_check_passed: Mapped[bool | None] = mapped_column(Boolean)
    format_repair_attempted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    language_repair_attempted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_runs.id"))


class RetrievedChunk(Base):
    __tablename__ = "retrieved_chunks"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    chunk_id: Mapped[str] = mapped_column(ForeignKey("chunks.id"), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    retrieval_score: Mapped[float | None] = mapped_column(Float)
    dense_score: Mapped[float | None] = mapped_column(Float)
    lexical_score: Mapped[float | None] = mapped_column(Float)
    retrieval_reason: Mapped[str | None] = mapped_column(Text)


class AdaptationProvenance(Base):
    __tablename__ = "adaptation_provenance"
    __table_args__ = (UniqueConstraint("run_id", "paragraph_index"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    paragraph_index: Mapped[int] = mapped_column(Integer, nullable=False)
    paragraph_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    transformation_type: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PromptBaseVersion(Base):
    __tablename__ = "prompt_base_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PromptAddendumVersion(Base):
    __tablename__ = "prompt_addendum_versions"
    __table_args__ = (
        Index("prompt_addendum_created_idx", "created_at", "version"),
        Index("prompt_addendum_one_active_idx", "is_active", unique=True, postgresql_where=text("is_active")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AIRun(Base):
    __tablename__ = "ai_runs"
    __table_args__ = (
        Index("ai_runs_created_idx", "created_at", "id"),
        Index("ai_runs_mode_idx", "mode", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    chapter_number: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    base_version: Mapped[int] = mapped_column(Integer, nullable=False)
    base_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    addendum_version: Mapped[int | None] = mapped_column(Integer)
    addendum_sha256: Mapped[str | None] = mapped_column(Text)
    assembled_prompt_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    assembled_prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    output_text: Mapped[str | None] = mapped_column(Text)
    finish_reason: Mapped[str | None] = mapped_column(Text)
    validation_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="started")


class TranslationJob(Base):
    __tablename__ = "translation_jobs"
    __table_args__ = (
        Index("translation_jobs_created_idx", "created_at"),
        Index("translation_jobs_model_idx", "model_config_id"),
        Index("translation_jobs_profile_idx", "profile_id"),
        Index(
            "translation_jobs_one_active_per_book_idx",
            "book_id",
            unique=True,
            postgresql_where=text("status IN ('pending','running','paused')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    book_id: Mapped[str] = mapped_column(Text, nullable=False)
    book_title: Mapped[str] = mapped_column(Text, nullable=False)
    model_config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_configs.id"), nullable=False)
    profile_id: Mapped[str] = mapped_column(ForeignKey("localization_profiles.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    total_segments: Mapped[int] = mapped_column(Integer, nullable=False)
    source_words: Mapped[int] = mapped_column(Integer, nullable=False)
    source_characters: Mapped[int] = mapped_column(Integer, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TranslationSegment(Base):
    __tablename__ = "translation_segments"
    __table_args__ = (
        UniqueConstraint("job_id", "chunk_id"),
        Index("translation_segments_queue_idx", "job_id", "status", "section_order", "chunk_index"),
        Index("translation_segments_chunk_idx", "chunk_id"),
        Index(
            "translation_segments_one_processing_per_job_idx",
            "job_id",
            unique=True,
            postgresql_where=text("status = 'processing'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("translation_jobs.id", ondelete="CASCADE"), nullable=False)
    chunk_id: Mapped[str] = mapped_column(ForeignKey("chunks.id"), nullable=False)
    section_id: Mapped[str] = mapped_column(Text, nullable=False)
    section_title: Mapped[str] = mapped_column(Text, nullable=False)
    section_order: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(Text, nullable=False)
    source_words: Mapped[int] = mapped_column(Integer, nullable=False)
    source_characters: Mapped[int] = mapped_column(Integer, nullable=False)
    source_paragraphs: Mapped[int] = mapped_column(Integer, nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text)
    translated_hash: Mapped[str | None] = mapped_column(Text)
    translated_words: Mapped[int | None] = mapped_column(Integer)
    translated_characters: Mapped[int | None] = mapped_column(Integer)
    translated_paragraphs: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    loss_flags: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    validation_details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_runs.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ChatThread(Base):
    __tablename__ = "chat_threads"
    __table_args__ = (
        Index("chat_threads_created_idx", "created_at"),
        Index("chat_threads_model_idx", "model_config_id"),
        Index("chat_threads_section_idx", "section_id"),
        Index("chat_threads_profile_idx", "profile_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    title: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    section_id: Mapped[str | None] = mapped_column(Text)
    model_config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_configs.id"), nullable=False)
    profile_id: Mapped[str] = mapped_column(ForeignKey("localization_profiles.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("chat_messages_thread_created_idx", "thread_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="completed")
    source_chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    error_message: Mapped[str | None] = mapped_column(Text)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_runs.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
