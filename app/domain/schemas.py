from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourcePassage(BaseModel):
    chunk_id: str
    section_id: str
    section_order: int
    section_title: str
    chunk_index: int
    page_start: int | None = None
    page_end: int | None = None
    text: str
    retrieval_reason: str
    retrieval_score: float | None = None
    dense_score: float | None = None
    lexical_score: float | None = None
    is_target: bool


class LocalizationProfileData(BaseModel):
    id: str
    name: str
    description: str | None = None
    rules: dict[str, Any]
    examples: list[Any] = Field(default_factory=list)
    enabled: bool = True
    updated_at: datetime | None = None


class RomanUrduGlossary(BaseModel):
    variant_to_canonical: dict[str, str] = Field(default_factory=dict)
    preferred_terms: dict[str, str] = Field(default_factory=dict)
    approved_technical_terms: list[str] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)


class ComponentHarness(BaseModel):
    purpose: str = Field(min_length=1, max_length=1200)
    instructions: str = Field(min_length=1, max_length=6000)


class AuthorHarnessSettings(BaseModel):
    personal_context: str = Field(min_length=1, max_length=6000)
    audience_context: str = Field(min_length=1, max_length=4000)
    brand_voice: str = Field(min_length=1, max_length=4000)
    literal_translation: ComponentHarness
    adaptation: ComponentHarness
    book_chat: ComponentHarness


class ContextPack(BaseModel):
    target_mode: Literal["section", "scenario"]
    target_section_id: str | None = None
    target_title: str
    source_passages: list[SourcePassage]
    localization_profile: LocalizationProfileData
    glossary: RomanUrduGlossary
    context_hash: str
    retrieval_mode: str


class GeneratedParagraph(BaseModel):
    text: str = Field(min_length=1)
    source_chunk_ids: list[str] = Field(min_length=1)
    transformation_type: Literal["direct_adaptation", "cultural_substitution", "localization_addition"]


class GeneratedAdaptation(BaseModel):
    title: str = Field(min_length=1)
    paragraphs: list[GeneratedParagraph] = Field(min_length=1)

    def markdown(self) -> str:
        return f"# {self.title}\n\n" + "\n\n".join(item.text for item in self.paragraphs)


class ValidationResult(BaseModel):
    passed: bool
    details: dict[str, Any] = Field(default_factory=dict)


class ValidationBundle(BaseModel):
    passed: bool
    script_check: ValidationResult
    english_ratio_check: ValidationResult
    glossary_check: ValidationResult
    structure_check: ValidationResult
    reviewer_check: ValidationResult | None = None


class AdaptationRequest(BaseModel):
    target_mode: Literal["section", "scenario"]
    section_id: str | None = None
    scenario: str | None = Field(default=None, max_length=6000)
    profile_id: str
    model_config_id: UUID
    operator_instruction: str | None = Field(default=None, max_length=4000)
    comparison_group_id: UUID | None = None

    @model_validator(mode="after")
    def validate_target(self) -> "AdaptationRequest":
        if self.target_mode == "section" and not self.section_id:
            raise ValueError("section_id is required in section mode")
        if self.target_mode == "scenario" and not (self.scenario and self.scenario.strip()):
            raise ValueError("scenario is required in scenario mode")
        return self


class CompareRequest(BaseModel):
    target_mode: Literal["section", "scenario"]
    section_id: str | None = None
    scenario: str | None = Field(default=None, max_length=6000)
    profile_id: str
    model_config_ids: list[UUID] = Field(min_length=2, max_length=3)
    operator_instruction: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def validate_target(self) -> "CompareRequest":
        if len(set(self.model_config_ids)) != len(self.model_config_ids):
            raise ValueError("model_config_ids must be unique")
        if self.target_mode == "section" and not self.section_id:
            raise ValueError("section_id is required in section mode")
        if self.target_mode == "scenario" and not (self.scenario and self.scenario.strip()):
            raise ValueError("scenario is required in scenario mode")
        return self


class UsageMetrics(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: Decimal | None = None
    latency_ms: int | None = None


class RetrievedChunkResult(BaseModel):
    chunk_id: str
    rank: int
    retrieval_score: float | None = None
    dense_score: float | None = None
    lexical_score: float | None = None
    retrieval_reason: str | None = None


class ProvenanceResult(BaseModel):
    paragraph_index: int
    paragraph_text: str
    source_chunk_ids: list[str]
    transformation_type: str


class RunResult(BaseModel):
    run_id: UUID
    comparison_group_id: UUID | None = None
    model_config_id: UUID | None = None
    model_name: str | None = None
    context_hash: str | None = None
    status: str
    title: str | None = None
    output_markdown: str | None = None
    candidate_output: str | None = None
    exportable: bool = False
    validation: dict[str, Any] = Field(default_factory=dict)
    usage: UsageMetrics = Field(default_factory=UsageMetrics)
    retrieved_chunks: list[RetrievedChunkResult] = Field(default_factory=list)
    provenance: list[ProvenanceResult] = Field(default_factory=list)
    error: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    ai_run_id: UUID | None = None


class CompareResult(BaseModel):
    comparison_group_id: UUID
    context_hash: str
    retrieved_chunk_ids: list[str]
    results: list[RunResult]


class SectionResult(BaseModel):
    section_id: str
    section_order: int
    display_title: str
    section_type: str | None = None
    chapter_number: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    chunk_count: int


class ProfileUpdate(BaseModel):
    description: str | None = None
    rules: dict[str, Any] | None = None
    enabled: bool | None = None


class ModelUpdate(BaseModel):
    display_name: str | None = None
    enabled: bool | None = None
    parameters: dict[str, Any] | None = None


class ModelResult(OrmModel):
    id: UUID
    config_key: str
    display_name: str
    litellm_model: str
    provider: str | None = None
    api_key_env: str
    api_base_env: str | None = None
    role: str
    parameters: dict[str, Any]
    priority: int
    enabled: bool
    available: bool
    last_tested_at: datetime | None = None
    last_test_error: str | None = None


class LLMResult(BaseModel):
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: Decimal | None = None
    raw_response: dict[str, Any] | None = None


class SystemPromptResult(BaseModel):
    text: str
    baseVersion: int
    baseSha256: str
    addendumVersion: int | None = None
    addendumSha256: str | None = None
    assembledSha256: str


class PromptBaseResult(BaseModel):
    content: str
    version: int
    sha256: str
    verified: bool


class PromptAddendumVersionResult(OrmModel):
    version: int
    content: str
    sha256: str
    created_at: datetime
    created_by: str
    note: str
    is_active: bool


class PromptAddendumResult(BaseModel):
    active: PromptAddendumVersionResult
    draft: PromptAddendumVersionResult | None = None
    history: list[PromptAddendumVersionResult] = Field(default_factory=list)


class PromptDraftRequest(BaseModel):
    content: str = Field(max_length=100_000)
    note: str = Field(default="", max_length=1000)


class PromptPublishRequest(PromptDraftRequest):
    expectedActiveVersion: int


class PromptRollbackRequest(BaseModel):
    toVersion: int = Field(ge=1)


class AIRunRequest(BaseModel):
    mode: Literal["adapt_chapter", "analyze", "discuss"]
    chapter_number: int | None = None
    source_text: str | None = None
    draft_text: str | None = None
    request: str | None = None


class AIRunExecution(BaseModel):
    run_id: UUID
    text: str
    status: str
    finish_reason: str | None = None
    validation: dict[str, Any] = Field(default_factory=dict)
    usage: UsageMetrics = Field(default_factory=UsageMetrics)


class AIRunAuditResult(OrmModel):
    id: UUID
    created_at: datetime
    mode: str
    chapter_number: int | None = None
    model: str
    params_json: dict[str, Any]
    base_version: int
    base_sha256: str
    addendum_version: int | None = None
    addendum_sha256: str | None = None
    assembled_prompt_sha256: str
    assembled_prompt_text: str
    input_text: str
    output_text: str | None = None
    finish_reason: str | None = None
    validation_json: dict[str, Any] = Field(default_factory=dict)
    status: str


class PassageResult(BaseModel):
    chunk_id: str
    section_id: str
    section_title: str
    chunk_index: int
    page_start: int | None = None
    page_end: int | None = None
    text: str


class TranslationCreate(BaseModel):
    model_config_id: UUID
    profile_id: str


class TranslationJobUpdate(BaseModel):
    model_config_id: UUID | None = None
    profile_id: str | None = None

    @model_validator(mode="after")
    def require_change(self) -> "TranslationJobUpdate":
        if self.model_config_id is None and self.profile_id is None:
            raise ValueError("Choose a model or cultural profile to update")
        return self


class TranslationSegmentResult(BaseModel):
    segment_id: UUID
    chunk_id: str
    section_id: str
    section_title: str
    section_order: int
    chunk_index: int
    segment_number: int | None = None
    status: str
    source_words: int
    source_characters: int
    translated_words: int | None = None
    translated_characters: int | None = None
    length_ratio: float | None = None
    loss_flags: list[str] = Field(default_factory=list)
    error_message: str | None = None
    ai_run_id: UUID | None = None


class TranslationJobResult(BaseModel):
    job_id: UUID
    book_id: str
    book_title: str
    model_config_id: UUID
    profile_id: str
    status: str
    total_segments: int
    completed_segments: int
    flagged_segments: int
    failed_segments: int
    pending_segments: int
    source_words: int
    source_characters: int
    translated_words: int
    translated_characters: int
    source_coverage_percent: float
    exact_structural_coverage: bool
    exportable: bool
    duplicate_prevented: bool = False
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    next_segment: TranslationSegmentResult | None = None
    prompt_run_id: UUID | None = None


class ChatThreadCreate(BaseModel):
    title: str = Field(default="New book conversation", min_length=1, max_length=160)
    scope: Literal["whole_book", "section"] = "whole_book"
    section_id: str | None = None
    model_config_id: UUID
    profile_id: str

    @model_validator(mode="after")
    def validate_scope(self) -> "ChatThreadCreate":
        if self.scope == "section" and not self.section_id:
            raise ValueError("section_id is required for a section chat")
        if self.scope == "whole_book":
            self.section_id = None
        return self


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=6000)


class ChatMessageResult(BaseModel):
    message_id: UUID
    role: str
    content: str
    status: str
    source_chunk_ids: list[str] = Field(default_factory=list)
    context_chunk_count: int | None = None
    expected_chunk_count: int | None = None
    context_section_count: int | None = None
    context_complete: bool = False
    created_at: datetime
    usage: UsageMetrics = Field(default_factory=UsageMetrics)
    ai_run_id: UUID | None = None


class ChatThreadResult(BaseModel):
    thread_id: UUID
    title: str
    scope: str
    section_id: str | None = None
    model_config_id: UUID
    profile_id: str
    created_at: datetime
    updated_at: datetime
    messages: list[ChatMessageResult] = Field(default_factory=list)
