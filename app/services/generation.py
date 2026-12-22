from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AIRun, AdaptationProvenance, AppSetting, RetrievedChunk, Run
from app.domain.schemas import (
    AIRunRequest,
    AdaptationRequest,
    AdaptationRevisionRequest,
    CompareRequest,
    CompareResult,
    ContextPack,
    ProvenanceResult,
    RetrievedChunkResult,
    RomanUrduGlossary,
    RunResult,
    UsageMetrics,
)
from app.services.ai_gateway import runAI
from app.services.asset_loader import load_glossary
from app.services.context_builder import build_context_pack
from app.services.localization import get_profile
from app.services.model_registry import get_model
from app.services.output_validation import adapted_text
from app.services.retrieval import retrieve_section
from app.services.system_prompt import buildSystemPrompt

REQUEST_TIMEOUT_SECONDS = 400.0


async def assemble_context(session: AsyncSession, request: AdaptationRequest) -> ContextPack:
    profile = await get_profile(session, request.profile_id)
    saved_glossary = await session.get(AppSetting, "glossary")
    glossary = RomanUrduGlossary.model_validate(saved_glossary.value) if saved_glossary else load_glossary()
    passages = await retrieve_section(session, request.section_id)
    title = next(item.section_title for item in passages if item.is_target)
    mode = "section_ordered"
    prompt = await buildSystemPrompt(session)
    return build_context_pack(
        target_mode=request.target_mode,
        target_section_id=request.section_id,
        target_title=title,
        passages=passages,
        profile=profile,
        glossary=glossary,
        prompt_version=f"base-{prompt.baseVersion}-addendum-{prompt.addendumVersion}",
        operator_instruction=None,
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
        ai_run_id=run.ai_run_id,
    )


async def run_adaptation(
    session: AsyncSession,
    request: AdaptationRequest,
    fixed_context: ContextPack | None = None,
    *,
    deadline: float | None = None,
    draft_text: str | None = None,
    revision_instruction: str | None = None,
    revises_run_id: UUID | None = None,
) -> RunResult:
    started = perf_counter()
    deadline = deadline if deadline is not None else started + REQUEST_TIMEOUT_SECONDS
    selected_model = await get_model(session, request.model_config_id)
    run = Run(
        comparison_group_id=request.comparison_group_id,
        run_type="revision" if revises_run_id else "adaptation",
        model_config_id=selected_model.id,
        profile_id=request.profile_id,
        target_section_id=request.section_id,
        target_mode=request.target_mode,
        status="started",
        user_instruction=revision_instruction,
        prompt_version="governed",
        metadata_json={"revises_run_id": str(revises_run_id)} if revises_run_id else {},
    )
    session.add(run)
    await session.flush()
    await session.commit()
    run_id = run.id
    stage = "loading source and instructions"
    try:
        async with asyncio.timeout(max(0.001, deadline - perf_counter())):
            context = fixed_context or await assemble_context(session, request)
            source_text = "\n\n".join(item.text for item in context.source_passages)
            run.context_hash = context.context_hash
            await _persist_retrieved(session, run.id, context)
            run.status = "generating"
            await session.commit()
            stage = "waiting for the model (includes any validation retry)"
            execution = await runAI(session, AIRunRequest(
                mode="adapt_chapter",
                source_text=source_text,
                draft_text=draft_text,
                request=revision_instruction,
            ), model_config_id=request.model_config_id)
            stage = "saving the result"
            run.ai_run_id = execution.run_id
            run.output_title = context.target_title
            run.output_text = execution.text if execution.status == "completed" else None
            run.candidate_output = execution.text
            run.validation_details = execution.validation
            run.status = "completed" if execution.status == "completed" else execution.status
            run.error_type = None
            run.error_message = None
            if execution.status == "incomplete":
                run.error_type = "output_truncated"
                run.error_message = "Output was still cut off after automatic continuations. Raise MAX_OUTPUT_TOKENS or lower reasoning_effort."
            elif execution.status != "completed":
                failures = "; ".join(str(item.get("message", item)) for item in execution.validation.get("hard_failures", []))
                run.error_type = "validation_error"
                run.error_message = f"AI output did not pass prompt-governance validation: {failures or 'see validation details'}"
            run.completed_at = datetime.now(UTC)
            run.latency_ms = int((perf_counter() - started) * 1000)
            for name in ("input_tokens", "output_tokens", "total_tokens", "estimated_cost_usd"):
                setattr(run, name, getattr(execution.usage, name))
            if execution.status == "completed" and request.target_mode == "section":
                audit_run = await session.get(AIRun, execution.run_id)
                if audit_run is None:
                    raise RuntimeError("The AI audit record is missing")
                reader_text = adapted_text(execution.text, audit_run.assembled_prompt_text)
                if reader_text:
                    session.add(AdaptationProvenance(
                        run_id=run.id,
                        paragraph_index=0,
                        paragraph_text=reader_text,
                        source_chunk_ids=[item.chunk_id for item in context.source_passages],
                        transformation_type="direct_adaptation",
                    ))
            await session.commit()
    except Exception as exc:
        await session.rollback()
        run = await session.get(Run, run_id)
        if run is None:
            raise
        run.status = "provider_failed" if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) else "failed"
        run.error_type = "request_timeout" if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) else getattr(exc, "error_type", "application_error")
        if isinstance(exc, TimeoutError):
            run.error_message = f"Total request limit of {REQUEST_TIMEOUT_SECONDS:.0f}s reached while {stage}. Use a shorter section or lower reasoning_effort."
        else:
            run.error_message = str(exc) or f"{type(exc).__name__} while {stage}"
        run.metadata_json = {**(run.metadata_json or {}), "failed_stage": stage, "exception": type(exc).__name__}
        run.completed_at = datetime.now(UTC)
        run.latency_ms = int((perf_counter() - started) * 1000)
        await session.commit()
    return await load_run_result(session, run_id)


async def revise_adaptation(
    session: AsyncSession,
    source_run_id: UUID,
    request: AdaptationRevisionRequest,
) -> RunResult:
    source = await session.get(Run, source_run_id)
    if source is None:
        raise ValueError("Adaptation not found")
    if source.target_mode != "section" or not source.target_section_id or not source.model_config_id:
        raise ValueError("Only a saved section adaptation can be revised")
    draft = source.output_text or source.candidate_output
    if not draft:
        raise ValueError("This adaptation has no draft to revise")
    adapted_request = AdaptationRequest(
        section_id=source.target_section_id,
        profile_id=source.profile_id or "NEUTRAL_ROMAN_URDU",
        model_config_id=source.model_config_id,
    )
    return await run_adaptation(
        session,
        adapted_request,
        draft_text=draft,
        revision_instruction=request.instruction,
        revises_run_id=source_run_id,
    )


async def gather_comparison_tasks(tasks):
    return await asyncio.gather(*tasks, return_exceptions=True)


async def compare_models(_session: AsyncSession, _request: CompareRequest) -> CompareResult:
    raise HTTPException(409, "Model comparison is unavailable while one governed model configuration is pinned")
