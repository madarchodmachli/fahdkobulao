from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID, uuid4

import orjson
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.exceptions import ProviderError, StructuredOutputError
from app.db.models import AdaptationProvenance, AppSetting, RetrievedChunk, Run
from app.domain.schemas import (
    AdaptationRequest,
    CompareRequest,
    CompareResult,
    ContextPack,
    GeneratedAdaptation,
    LLMResult,
    ProvenanceResult,
    RetrievedChunkResult,
    RunResult,
    RomanUrduGlossary,
    UsageMetrics,
    ValidationBundle,
    ValidationResult,
)
from app.services.asset_loader import load_glossary
from app.services.author_persona import author_persona_manifest
from app.services.context_builder import build_context_pack
from app.services.llm_gateway import gateway, safe_provider_message
from app.services.localization import get_profile
from app.services.model_registry import get_model
from app.services.prompt_builder import (
    build_adaptation_messages,
    build_format_repair_messages,
    build_integrity_repair_messages,
    build_language_repair_messages,
)
from app.services.provenance import persist_provenance
from app.services.retrieval import retrieve_scenario, retrieve_section
from app.services.roman_urdu import validate_generated_adaptation
from app.services.reviewer import review_adaptation

JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.IGNORECASE | re.DOTALL)
REQUEST_TIMEOUT_SECONDS = 230.0
USAGE_FIELDS = ("input_tokens", "output_tokens", "total_tokens", "estimated_cost_usd")


@dataclass
class GenerationExecution:
    initial_candidate: str | None = None
    generated: GeneratedAdaptation | None = None
    validation: ValidationBundle | None = None
    format_repair_attempted: bool = False
    language_repair_attempted: bool = False
    attempts: list[dict] = field(default_factory=list)

    @property
    def final_candidate(self) -> str | None:
        return next((item["candidate"] for item in reversed(self.attempts) if "candidate" in item), None)

    def usage_accounting(self) -> dict:
        known = {}
        complete = {}
        for name in USAGE_FIELDS:
            values = [item.get(name) for item in self.attempts if item.get(name) is not None]
            if name == "estimated_cost_usd":
                values = [Decimal(str(value)) for value in values]
            total = sum(values) if values else None
            known[name] = str(total) if isinstance(total, Decimal) else total
            complete[name] = bool(self.attempts) and len(values) == len(self.attempts)
        return {"known_usage": known, "usage_complete": complete}

    @property
    def llm_result(self) -> LLMResult:
        accounting = self.usage_accounting()
        return LLMResult(
            text=self.final_candidate or "", model="",
            **{name: accounting["known_usage"][name] if accounting["usage_complete"][name] else None for name in USAGE_FIELDS},
        )


def parse_generated_adaptation(candidate: str) -> GeneratedAdaptation:
    cleaned = candidate.strip()
    match = JSON_FENCE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    try:
        payload = orjson.loads(cleaned)
        return GeneratedAdaptation.model_validate(payload)
    except (orjson.JSONDecodeError, ValidationError, TypeError) as exc:
        raise StructuredOutputError("Generated output is not valid adaptation JSON") from exc


def invalid_structure_validation() -> ValidationBundle:
    unchecked = ValidationResult(passed=False, details={"not_checked": "Output could not be parsed"})
    return ValidationBundle(
        passed=False, script_check=unchecked, english_ratio_check=unchecked, glossary_check=unchecked,
        structure_check=ValidationResult(passed=False, details={"errors": ["Output is not valid adaptation JSON after repair"]}),
    )


async def generate_validated_candidate(
    model, request: AdaptationRequest, context: ContextPack, llm_gateway=gateway, status_callback=None,
    *, execution: GenerationExecution | None = None, progress_callback=None,
) -> GenerationExecution:
    execution = execution if execution is not None else GenerationExecution()

    async def attempt(kind: str, messages: list[dict[str, str]]) -> str:
        started = perf_counter()
        item = {"kind": kind, "status": "started", "started_at": datetime.now(UTC).isoformat()}
        execution.attempts.append(item)
        if progress_callback:
            await progress_callback(execution)
        try:
            response = await llm_gateway.generate(model, messages)
        except asyncio.CancelledError:
            item.update(status="interrupted", error_type="request_timeout", latency_ms=int((perf_counter() - started) * 1000))
            raise
        except Exception as exc:
            item.update(status="failed", error_type=getattr(exc, "error_type", "application_error"),
                        error_message=safe_provider_message(exc), latency_ms=int((perf_counter() - started) * 1000))
            if progress_callback:
                await progress_callback(execution)
            raise
        item.update(response.model_dump(mode="json", include=set(USAGE_FIELDS) | {"model"}))
        item.update(status="succeeded", candidate=response.text, latency_ms=int((perf_counter() - started) * 1000))
        if kind == "generation":
            execution.initial_candidate = response.text
        if progress_callback:
            await progress_callback(execution)
        return response.text

    candidate = await attempt("generation", build_adaptation_messages(request, context))
    try:
        generated = parse_generated_adaptation(candidate)
    except StructuredOutputError:
        execution.format_repair_attempted = True
        if status_callback:
            await status_callback("repairing")
        candidate = await attempt("format_repair", build_format_repair_messages(candidate))
        try:
            generated = parse_generated_adaptation(candidate)
        except StructuredOutputError:
            execution.validation = invalid_structure_validation()
            return execution
    if status_callback:
        await status_callback("validating")
    validation = validate_generated_adaptation(generated, context)
    if not validation.passed:
        execution.language_repair_attempted = True
        if status_callback:
            await status_callback("repairing")
        original = generated
        candidate = await attempt("language_repair", build_language_repair_messages(generated, validation, context))
        try:
            generated = parse_generated_adaptation(candidate)
        except StructuredOutputError:
            execution.validation = invalid_structure_validation()
            return execution
        if status_callback:
            await status_callback("validating")
        validation = validate_generated_adaptation(generated, context, original=original)
    execution.generated = generated
    execution.validation = validation
    return execution


async def repair_integrity_candidate(
    model,
    context: ContextPack,
    generated: GeneratedAdaptation,
    reviewer_findings: dict,
    execution: GenerationExecution,
    llm_gateway=gateway,
) -> tuple[GeneratedAdaptation | None, ValidationBundle | None]:
    started = perf_counter()
    item = {
        "kind": "integrity_repair",
        "status": "started",
        "started_at": datetime.now(UTC).isoformat(),
        "reviewer_findings": reviewer_findings,
    }
    execution.attempts.append(item)
    try:
        response = await llm_gateway.generate(
            model,
            build_integrity_repair_messages(generated, reviewer_findings, context),
        )
    except Exception as exc:
        item.update(
            status="failed",
            error_type=getattr(exc, "error_type", "application_error"),
            error_message=safe_provider_message(exc),
            latency_ms=int((perf_counter() - started) * 1000),
        )
        return None, None
    item.update(response.model_dump(mode="json", include=set(USAGE_FIELDS) | {"model"}))
    item.update(status="succeeded", candidate=response.text, latency_ms=int((perf_counter() - started) * 1000))
    try:
        repaired = parse_generated_adaptation(response.text)
    except StructuredOutputError:
        item["parse_error"] = "Integrity repair did not return valid adaptation JSON"
        return None, None
    validation = validate_generated_adaptation(repaired, context)
    return repaired, validation


async def assemble_context(session: AsyncSession, request: AdaptationRequest) -> ContextPack:
    profile = await get_profile(session, request.profile_id)
    saved_glossary = await session.get(AppSetting, "glossary")
    glossary = RomanUrduGlossary.model_validate(saved_glossary.value) if saved_glossary else load_glossary()
    for key in ("english_ratio_threshold", "maximum_consecutive_english_words"):
        configured = await session.get(AppSetting, key)
        if configured is not None:
            glossary.settings[key] = configured.value
    if request.target_mode == "section":
        passages = await retrieve_section(session, request.section_id or "")
        title = next(item.section_title for item in passages if item.is_target)
        mode = "section_ordered"
    else:
        passages, mode = await retrieve_scenario(session, request.scenario or "")
        title = request.scenario or "Scenario"
    return build_context_pack(
        target_mode=request.target_mode,
        target_section_id=request.section_id,
        target_title=title,
        passages=passages,
        profile=profile,
        glossary=glossary,
        prompt_version=get_settings().prompt_version,
        operator_instruction=request.operator_instruction,
        retrieval_mode=mode,
    )


async def _persist_retrieved(session: AsyncSession, run_id: UUID, context: ContextPack) -> None:
    for rank, passage in enumerate(context.source_passages, start=1):
        session.add(RetrievedChunk(
            run_id=run_id,
            chunk_id=passage.chunk_id,
            rank=rank,
            retrieval_score=passage.retrieval_score,
            dense_score=passage.dense_score,
            lexical_score=passage.lexical_score,
            retrieval_reason=passage.retrieval_reason,
        ))


async def load_run_result(session: AsyncSession, run_id: UUID) -> RunResult:
    run = await session.get(Run, run_id)
    if run is None:
        raise ValueError(f"Unknown run: {run_id}")
    model = await get_model(session, run.model_config_id, require_available=False) if run.model_config_id else None
    retrieved = (await session.execute(
        select(RetrievedChunk).where(RetrievedChunk.run_id == run_id).order_by(RetrievedChunk.rank)
    )).scalars().all()
    provenance = (await session.execute(
        select(AdaptationProvenance).where(AdaptationProvenance.run_id == run_id).order_by(AdaptationProvenance.paragraph_index)
    )).scalars().all()
    return RunResult(
        run_id=run.id,
        comparison_group_id=run.comparison_group_id,
        model_config_id=run.model_config_id,
        model_name=model.display_name if model else None,
        context_hash=run.context_hash,
        status=run.status,
        title=run.output_title,
        output_markdown=run.output_text,
        candidate_output=run.candidate_output if run.status != "completed" else None,
        exportable=run.status == "completed",
        validation=run.validation_details or {},
        usage=UsageMetrics(
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            total_tokens=run.total_tokens,
            estimated_cost_usd=run.estimated_cost_usd,
            latency_ms=run.latency_ms,
        ),
        retrieved_chunks=[RetrievedChunkResult.model_validate(item, from_attributes=True) for item in retrieved],
        provenance=[ProvenanceResult.model_validate(item, from_attributes=True) for item in provenance],
        metadata=run.metadata_json or {},
        error={"type": run.error_type, "message": run.error_message, "run_id": str(run.id)} if run.error_type else None,
    )


def _apply_execution(run: Run, execution: GenerationExecution) -> None:
    run.format_repair_attempted = execution.format_repair_attempted
    run.language_repair_attempted = execution.language_repair_attempted
    run.candidate_output = execution.final_candidate
    run.metadata_json = {
        **(run.metadata_json or {}),
        "author_persona": author_persona_manifest(),
        "initial_candidate": execution.initial_candidate,
        "final_candidate": execution.final_candidate,
        "attempts": [dict(item) for item in execution.attempts],
        **execution.usage_accounting(),
    }
    for name in USAGE_FIELDS:
        setattr(run, name, getattr(execution.llm_result, name))


async def run_adaptation(
    session: AsyncSession, request: AdaptationRequest, fixed_context: ContextPack | None = None,
    *, deadline: float | None = None,
) -> RunResult:
    started = perf_counter()
    deadline = deadline if deadline is not None else started + REQUEST_TIMEOUT_SECONDS
    run = Run(
        comparison_group_id=request.comparison_group_id,
        run_type="comparison" if request.comparison_group_id else "adaptation",
        model_config_id=request.model_config_id,
        profile_id=request.profile_id,
        target_section_id=request.section_id,
        target_mode=request.target_mode,
        status="started",
        user_instruction=request.operator_instruction,
        prompt_version=get_settings().prompt_version,
    )
    session.add(run)
    await session.flush()
    await session.commit()
    run_id = run.id
    execution = GenerationExecution()
    try:
        async with asyncio.timeout(max(0, deadline - perf_counter())):
            model = await get_model(session, request.model_config_id)
            context = fixed_context or await assemble_context(session, request)
            run.context_hash = context.context_hash
            await _persist_retrieved(session, run.id, context)
            run.status = "generating"
            await session.commit()

            async def update_status(status: str) -> None:
                run.status = status
                await session.commit()

            async def persist_progress(progress: GenerationExecution) -> None:
                _apply_execution(run, progress)
                await session.commit()

            await generate_validated_candidate(
                model, request, context, status_callback=update_status,
                execution=execution, progress_callback=persist_progress,
            )
            generated = execution.generated
            validation = execution.validation or invalid_structure_validation()
            if generated is not None and validation.passed:
                review = await review_adaptation(session, context, generated)
                if review.validation is not None:
                    validation.reviewer_check = review.validation
                    validation.passed = validation.passed and review.validation.passed
                    review_attempt = {
                        "kind": "integrity_review",
                        "status": "succeeded" if review.usage is not None else "failed",
                    }
                    if review.usage is not None:
                        review_attempt.update(review.usage.model_dump(
                            mode="json", include=set(USAGE_FIELDS) | {"model"},
                        ))
                    else:
                        review_attempt["error_message"] = review.validation.details.get("error", "Integrity review failed")
                    execution.attempts.append(review_attempt)
                    concrete_issues = any(
                        review.validation.details.get(name)
                        for name in ("omissions", "unsupported_additions", "meaning_changes")
                    )
                    if not review.validation.passed and review.usage is not None and concrete_issues:
                        repaired, repaired_validation = await repair_integrity_candidate(
                            model,
                            context,
                            generated,
                            review.validation.details,
                            execution,
                        )
                        if repaired is not None and repaired_validation is not None:
                            generated = repaired
                            validation = repaired_validation
                            execution.generated = repaired
                            execution.validation = repaired_validation
                            if validation.passed:
                                recheck = await review_adaptation(session, context, repaired)
                                if recheck.validation is not None:
                                    validation.reviewer_check = recheck.validation
                                    validation.passed = validation.passed and recheck.validation.passed
                                    recheck_attempt = {
                                        "kind": "integrity_recheck",
                                        "status": "succeeded" if recheck.usage is not None else "failed",
                                    }
                                    if recheck.usage is not None:
                                        recheck_attempt.update(recheck.usage.model_dump(
                                            mode="json", include=set(USAGE_FIELDS) | {"model"},
                                        ))
                                    else:
                                        recheck_attempt["error_message"] = recheck.validation.details.get(
                                            "error", "Integrity recheck failed"
                                        )
                                    execution.attempts.append(recheck_attempt)
                        await persist_progress(execution)
            _apply_execution(run, execution)
            run.validation_details = validation.model_dump(mode="json")
            run.script_check_passed = validation.script_check.passed
            run.english_ratio_passed = validation.english_ratio_check.passed
            run.glossary_check_passed = validation.glossary_check.passed
            run.structure_check_passed = validation.structure_check.passed
            run.reviewer_check_passed = validation.reviewer_check.passed if validation.reviewer_check else None
            if generated is not None:
                await persist_provenance(session, run.id, generated)
            if validation.passed and generated is not None:
                run.status = "completed"
                run.output_title = generated.title
                run.output_text = generated.markdown()
            else:
                run.status = "validation_failed"
                run.error_type = "validation_error"
                run.error_message = (
                    "Draft did not pass the source-integrity review. See the specific findings below."
                    if validation.reviewer_check is not None and not validation.reviewer_check.passed
                    else "Generated output did not pass required Roman Urdu validation"
                )
            run.completed_at = datetime.now(UTC)
            run.latency_ms = int((perf_counter() - started) * 1000)
            await session.commit()
    except Exception as exc:
        # SQL failures leave the transaction unusable, and rollback expires ORM instances.
        await session.rollback()
        run = await session.get(Run, run_id)
        if run is None:
            raise RuntimeError("The persisted generation run could not be recovered") from exc
        _apply_execution(run, execution)
        run.output_text = None
        run.output_title = None
        run.status = "provider_failed" if isinstance(exc, (ProviderError, TimeoutError)) else "failed"
        run.error_type = "request_timeout" if isinstance(exc, TimeoutError) else getattr(exc, "error_type", "application_error")
        run.error_message = safe_provider_message(exc) if isinstance(exc, (ProviderError, TimeoutError)) else "The request could not be completed. Check the selected model, source and configuration."
        run.completed_at = datetime.now(UTC)
        run.latency_ms = int((perf_counter() - started) * 1000)
        await session.commit()
    return await load_run_result(session, run_id)


async def _run_in_new_session(request: AdaptationRequest, context: ContextPack, deadline: float) -> RunResult:
    async with SessionFactory() as session:
        return await run_adaptation(session, request, fixed_context=context, deadline=deadline)


async def gather_comparison_tasks(tasks):
    return await asyncio.gather(*tasks, return_exceptions=True)


async def compare_models(session: AsyncSession, request: CompareRequest) -> CompareResult:
    deadline = perf_counter() + REQUEST_TIMEOUT_SECONDS
    group_id = uuid4()
    base = AdaptationRequest(
        target_mode=request.target_mode,
        section_id=request.section_id,
        scenario=request.scenario,
        profile_id=request.profile_id,
        model_config_id=request.model_config_ids[0],
        operator_instruction=request.operator_instruction,
    )
    async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
        context = await assemble_context(session, base)
    tasks = [
        _run_in_new_session(
            base.model_copy(update={"model_config_id": model_id, "comparison_group_id": group_id}),
            context,
            deadline,
        )
        for model_id in request.model_config_ids
    ]
    raw = await gather_comparison_tasks(tasks)
    results: list[RunResult] = []
    for model_id, item in zip(request.model_config_ids, raw, strict=True):
        if isinstance(item, Exception):
            # An infrastructure failure may prevent even the initial INSERT. Never return a
            # made-up run identifier: recover a real committed row, or surface that failure.
            await session.rollback()
            persisted = (await session.execute(select(Run).where(
                Run.comparison_group_id == group_id, Run.model_config_id == model_id,
            ))).scalar_one_or_none()
            if persisted is None:
                persisted = Run(
                    comparison_group_id=group_id, run_type="comparison", model_config_id=model_id,
                    profile_id=request.profile_id, target_section_id=request.section_id,
                    target_mode=request.target_mode, status="failed", user_instruction=request.operator_instruction,
                    prompt_version=get_settings().prompt_version, context_hash=context.context_hash,
                    error_type="application_error", error_message="The comparison run could not be completed.",
                    completed_at=datetime.now(UTC),
                )
                session.add(persisted)
                await session.flush()
                await _persist_retrieved(session, persisted.id, context)
            elif persisted.status not in {"completed", "validation_failed", "provider_failed", "failed"}:
                persisted.status = "failed"
                persisted.error_type = "application_error"
                persisted.error_message = "The comparison run was interrupted."
                persisted.completed_at = datetime.now(UTC)
            await session.commit()
            results.append(await load_run_result(session, persisted.id))
        else:
            results.append(item)
    return CompareResult(
        comparison_group_id=group_id,
        context_hash=context.context_hash,
        retrieved_chunk_ids=[item.chunk_id for item in context.source_passages],
        results=results,
    )
