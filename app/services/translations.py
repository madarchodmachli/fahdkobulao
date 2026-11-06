from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Chunk, LocalizationProfile, ModelConfig, Run, TranslationJob, TranslationSegment, ChatMessage
from app.domain.schemas import TranslationCreate, TranslationJobResult, TranslationJobUpdate, TranslationSegmentResult
from app.services.author_harness import compose_harness_system, harness_manifest, load_author_harness
from app.services.llm_gateway import gateway, generation_parameters, safe_provider_message
from app.services.prompt_builder import prompt
from app.services.reviewer import review_translation

WORD = re.compile(r"\S+")
NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*\b")
NON_LATIN_SCRIPT = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]")
FENCE = re.compile(r"^\s*```(?:text)?\s*(.*?)\s*```\s*$", re.I | re.S)
ACTIVE_JOB_STATUSES = ("pending", "running", "paused")
FINISHED_JOB_STATUSES = ("completed", "review_required", "cancelled")


def _paragraphs(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", text.strip()) if part.strip()]


def _count(text: str) -> tuple[int, int, int]:
    return len(WORD.findall(text)), len(text), max(1, len(_paragraphs(text)))


def audit_translation(source: str, translated: str, finish_reason: str | None = None) -> tuple[list[str], dict]:
    source_words, source_chars, source_paragraphs = _count(source)
    translated_words, translated_chars, translated_paragraphs = _count(translated)
    ratio = translated_chars / source_chars if source_chars else 0.0
    flags: list[str] = []
    if not translated.strip():
        flags.append("empty_translation")
    if translated_paragraphs != source_paragraphs:
        flags.append("paragraph_count_mismatch")
    missing_numbers = sorted(set(NUMBER.findall(source)) - set(NUMBER.findall(translated)))
    if missing_numbers:
        flags.append("missing_numbers")
    if ratio < 0.55:
        flags.append("suspiciously_short")
    if ratio > 1.9:
        flags.append("suspiciously_long")
    if finish_reason == "length":
        flags.append("provider_truncation")
    if NON_LATIN_SCRIPT.search(translated):
        flags.append("non_latin_script")
    details = {
        "source_words": source_words, "source_characters": source_chars, "source_paragraphs": source_paragraphs,
        "translated_words": translated_words, "translated_characters": translated_chars,
        "translated_paragraphs": translated_paragraphs, "length_ratio": round(ratio, 4),
        "missing_numbers": missing_numbers, "finish_reason": finish_reason,
        "measurement_note": "Structural coverage detects omissions and truncation risk; it cannot prove semantic equivalence.",
    }
    return flags, details


def _combined_usage(primary, reviewer, field: str, *, review_attempted: bool):
    primary_value = getattr(primary, field)
    if not review_attempted:
        return primary_value
    if reviewer is None:
        return None
    reviewer_value = getattr(reviewer, field)
    if primary_value is None or reviewer_value is None:
        return None
    return primary_value + reviewer_value


async def _ready_model(session: AsyncSession, model_id: UUID) -> ModelConfig:
    model = await session.get(ModelConfig, model_id)
    if model is None or not model.enabled or not model.available or model.role != "generator":
        raise HTTPException(422, "Select an available generation model")
    try:
        generation_parameters(model.parameters, model.litellm_model)
    except (ValueError, TypeError):
        raise HTTPException(422, "The selected model has invalid generation settings") from None
    return model


async def enforce_generation_quota(session: AsyncSession) -> None:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    adaptations = await session.scalar(select(func.count()).select_from(Run).where(Run.started_at >= today)) or 0
    translations = await session.scalar(select(func.count()).select_from(TranslationSegment).where(
        TranslationSegment.attempt_count > 0, TranslationSegment.updated_at >= today,
    )) or 0
    chats = await session.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.role == "assistant", ChatMessage.created_at >= today)) or 0
    if adaptations + translations + chats >= get_settings().daily_generation_limit:
        raise HTTPException(429, "Daily generation limit reached. Resume tomorrow or adjust the limit for your provider quota.")


def _segment_result(row: TranslationSegment) -> TranslationSegmentResult:
    ratio = None
    if row.translated_characters is not None and row.source_characters:
        ratio = round(row.translated_characters / row.source_characters, 4)
    return TranslationSegmentResult(
        segment_id=row.id, chunk_id=row.chunk_id, section_id=row.section_id, section_title=row.section_title,
        section_order=row.section_order, chunk_index=row.chunk_index, status=row.status,
        source_words=row.source_words, source_characters=row.source_characters,
        translated_words=row.translated_words, translated_characters=row.translated_characters,
        length_ratio=ratio, loss_flags=list(row.loss_flags or []), error_message=row.error_message,
    )


async def load_translation_job(
    session: AsyncSession,
    job_id: UUID,
    *,
    duplicate_prevented: bool = False,
) -> TranslationJobResult:
    job = await session.get(TranslationJob, job_id)
    if job is None:
        raise HTTPException(404, "Translation job not found")
    await session.refresh(job)
    row = (await session.execute(select(
        func.count(TranslationSegment.id).filter(TranslationSegment.status == "completed").label("completed"),
        func.count(TranslationSegment.id).filter(TranslationSegment.status == "flagged").label("flagged"),
        func.count(TranslationSegment.id).filter(TranslationSegment.status == "failed").label("failed"),
        func.count(TranslationSegment.id).filter(TranslationSegment.status.in_(("pending", "processing"))).label("pending"),
        func.coalesce(func.sum(TranslationSegment.source_characters).filter(TranslationSegment.status.in_(("completed", "flagged"))), 0).label("covered_chars"),
        func.coalesce(func.sum(TranslationSegment.translated_words).filter(TranslationSegment.status.in_(("completed", "flagged"))), 0).label("translated_words"),
        func.coalesce(func.sum(TranslationSegment.translated_characters).filter(TranslationSegment.status.in_(("completed", "flagged"))), 0).label("translated_chars"),
    ).where(TranslationSegment.job_id == job_id))).one()
    next_row = (await session.execute(select(TranslationSegment).where(
        TranslationSegment.job_id == job_id,
        TranslationSegment.status.in_(("pending", "processing", "failed")),
    ).order_by(TranslationSegment.section_order, TranslationSegment.chunk_index).limit(1))).scalar_one_or_none()
    segment_number = None
    if next_row is not None:
        segment_number = await session.scalar(select(func.count()).select_from(TranslationSegment).where(
            TranslationSegment.job_id == job_id,
            or_(
                TranslationSegment.section_order < next_row.section_order,
                and_(
                    TranslationSegment.section_order == next_row.section_order,
                    TranslationSegment.chunk_index <= next_row.chunk_index,
                ),
            ),
        )) or 1
    finished = int(row.completed) + int(row.flagged)
    coverage = (int(row.covered_chars) / job.source_characters * 100) if job.source_characters else 0.0
    if finished == job.total_segments and job.status != "cancelled":
        final_status = "review_required" if row.flagged else "completed"
        if job.status != final_status:
            job.status = final_status
            job.completed_at = job.completed_at or datetime.now(UTC)
            await session.commit()
    return TranslationJobResult(
        job_id=job.id, book_id=job.book_id, book_title=job.book_title,
        model_config_id=job.model_config_id, profile_id=job.profile_id, status=job.status,
        total_segments=job.total_segments, completed_segments=int(row.completed), flagged_segments=int(row.flagged),
        failed_segments=int(row.failed), pending_segments=int(row.pending), source_words=job.source_words,
        source_characters=job.source_characters, translated_words=int(row.translated_words),
        translated_characters=int(row.translated_chars), source_coverage_percent=round(coverage, 2),
        exact_structural_coverage=finished == job.total_segments and not row.flagged,
        exportable=finished == job.total_segments, duplicate_prevented=duplicate_prevented,
        created_at=job.created_at, updated_at=job.updated_at, completed_at=job.completed_at,
        next_segment=(
            _segment_result(next_row).model_copy(update={"segment_number": int(segment_number)})
            if next_row else None
        ),
    )


async def create_translation_job(session: AsyncSession, request: TranslationCreate) -> TranslationJobResult:
    await _ready_model(session, request.model_config_id)
    profile = await session.get(LocalizationProfile, request.profile_id)
    if profile is None or not profile.enabled:
        raise HTTPException(422, "Select an enabled localization profile")
    chunks = list((await session.execute(select(Chunk).order_by(Chunk.section_order, Chunk.chunk_index))).scalars().all())
    if not chunks:
        raise HTTPException(409, "The source corpus is empty")
    active_id = await session.scalar(select(TranslationJob.id).where(
        TranslationJob.book_id == chunks[0].book_id,
        TranslationJob.status.in_(ACTIVE_JOB_STATUSES),
    ).order_by(TranslationJob.created_at.asc()).limit(1))
    if active_id is not None:
        return await load_translation_job(session, active_id, duplicate_prevented=True)
    source_words = sum(_count(row.text)[0] for row in chunks)
    source_chars = sum(len(row.text) for row in chunks)
    job = TranslationJob(
        book_id=chunks[0].book_id, book_title=chunks[0].book_title, model_config_id=request.model_config_id,
        profile_id=request.profile_id, status="pending", total_segments=len(chunks),
        source_words=source_words, source_characters=source_chars,
    )
    session.add(job)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        active_id = await session.scalar(select(TranslationJob.id).where(
            TranslationJob.book_id == chunks[0].book_id,
            TranslationJob.status.in_(ACTIVE_JOB_STATUSES),
        ).order_by(TranslationJob.created_at.asc()).limit(1))
        if active_id is None:
            raise
        return await load_translation_job(session, active_id, duplicate_prevented=True)
    for row in chunks:
        words, chars, paragraphs = _count(row.text)
        session.add(TranslationSegment(
            job_id=job.id, chunk_id=row.id, section_id=row.section_id,
            section_title=row.display_title or row.section_title or row.section_id,
            section_order=row.section_order, chunk_index=row.chunk_index, source_text=row.text,
            source_hash=hashlib.sha256(row.text.encode()).hexdigest(), source_words=words,
            source_characters=chars, source_paragraphs=paragraphs, status="pending",
        ))
    await session.commit()
    return await load_translation_job(session, job.id)


async def list_translation_jobs(session: AsyncSession) -> list[TranslationJobResult]:
    ids = (await session.execute(select(TranslationJob.id).order_by(TranslationJob.created_at.desc()).limit(30))).scalars().all()
    return [await load_translation_job(session, item) for item in ids]


async def process_next_segment(session: AsyncSession, job_id: UUID) -> TranslationJobResult:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status == "paused":
        raise HTTPException(409, "This translation is paused. Resume it before translating another passage.")
    if job.status in FINISHED_JOB_STATUSES:
        return await load_translation_job(session, job_id)
    stale = datetime.now(UTC) - timedelta(minutes=10)
    await session.execute(update(TranslationSegment).where(
        TranslationSegment.job_id == job_id, TranslationSegment.status == "processing",
        TranslationSegment.processing_started_at < stale,
    ).values(status="pending", processing_started_at=None, error_message="Recovered after an interrupted request"))
    processing_id = await session.scalar(select(TranslationSegment.id).where(
        TranslationSegment.job_id == job_id,
        TranslationSegment.status == "processing",
    ).limit(1))
    if processing_id is not None:
        await session.commit()
        return await load_translation_job(session, job_id)
    model = await _ready_model(session, job.model_config_id)
    await enforce_generation_quota(session)
    segment = (await session.execute(select(TranslationSegment).where(
        TranslationSegment.job_id == job_id, TranslationSegment.status == "pending",
    ).order_by(TranslationSegment.section_order, TranslationSegment.chunk_index).with_for_update(skip_locked=True).limit(1))).scalar_one_or_none()
    if segment is None:
        await session.commit()
        return await load_translation_job(session, job_id)
    profile = await session.get(LocalizationProfile, job.profile_id)
    harness = await load_author_harness(session)
    segment.status = "processing"
    segment_id = segment.id
    segment.processing_started_at = datetime.now(UTC)
    segment.attempt_count += 1
    segment.error_message = None
    job.status = "running"
    job.started_at = job.started_at or datetime.now(UTC)
    await session.commit()  # Persist the claim before the external model call.
    user = prompt("translate_user.txt").format(
        chunk_id=segment.chunk_id, section_title=segment.section_title,
        paragraph_count=segment.source_paragraphs, profile_name=profile.name,
        profile_rules_json=json.dumps(profile.rules, ensure_ascii=False, sort_keys=True),
        source_text=segment.source_text,
    )
    try:
        result = await gateway.generate(model, [
            {
                "role": "system",
                "content": compose_harness_system("literal_translation", prompt("translate_system.txt"), harness),
            },
            {"role": "user", "content": user},
        ])
        translated = result.text.strip()
        match = FENCE.match(translated)
        if match:
            translated = match.group(1).strip()
        finish_reason = (result.raw_response or {}).get("finish_reason")
        flags, details = audit_translation(segment.source_text, translated, finish_reason)
        details["author_harness"] = harness_manifest(harness, "literal_translation")
        review = await review_translation(
            session,
            chunk_id=segment.chunk_id,
            source=segment.source_text,
            translated=translated,
        )
        if review.validation is not None:
            details["reviewer_check"] = review.validation.model_dump(mode="json")
            if not review.validation.passed:
                flags.append("semantic_review_failed")
        words, chars, paragraphs = _count(translated)
        segment.translated_text = translated
        segment.translated_hash = hashlib.sha256(translated.encode()).hexdigest()
        segment.translated_words = words
        segment.translated_characters = chars
        segment.translated_paragraphs = paragraphs
        segment.loss_flags = flags
        segment.validation_details = details
        segment.status = "flagged" if flags else "completed"
        review_attempted = review.validation is not None
        segment.input_tokens = _combined_usage(result, review.usage, "input_tokens", review_attempted=review_attempted)
        segment.output_tokens = _combined_usage(result, review.usage, "output_tokens", review_attempted=review_attempted)
        segment.total_tokens = _combined_usage(result, review.usage, "total_tokens", review_attempted=review_attempted)
        segment.estimated_cost_usd = _combined_usage(
            result,
            review.usage,
            "estimated_cost_usd",
            review_attempted=review_attempted,
        )
        segment.completed_at = datetime.now(UTC)
        segment.processing_started_at = None
        await session.commit()
    except Exception as exc:
        await session.rollback()
        segment = await session.get(TranslationSegment, segment_id)
        segment.status = "failed"
        segment.processing_started_at = None
        segment.error_message = safe_provider_message(exc)
        await session.commit()
        raise
    return await load_translation_job(session, job_id)


async def pause_translation_job(session: AsyncSession, job_id: UUID) -> TranslationJobResult:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status in FINISHED_JOB_STATUSES:
        return await load_translation_job(session, job_id)
    job.status = "paused"
    await session.commit()
    return await load_translation_job(session, job_id)


async def resume_translation_job(session: AsyncSession, job_id: UUID) -> TranslationJobResult:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status == "cancelled":
        raise HTTPException(409, "A cancelled translation cannot be resumed. Delete it and create a new job.")
    if job.status in ("completed", "review_required"):
        return await load_translation_job(session, job_id)
    job.status = "running"
    job.completed_at = None
    await session.commit()
    return await load_translation_job(session, job_id)


async def cancel_translation_job(session: AsyncSession, job_id: UUID) -> TranslationJobResult:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status in ("completed", "review_required"):
        raise HTTPException(409, "A completed translation does not need cancelling. You can delete it instead.")
    job.status = "cancelled"
    job.completed_at = datetime.now(UTC)
    await session.commit()
    return await load_translation_job(session, job_id)


async def update_translation_job(
    session: AsyncSession,
    job_id: UUID,
    update_request: TranslationJobUpdate,
) -> TranslationJobResult:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status not in ("pending", "paused"):
        raise HTTPException(409, "Pause the translation before changing its model or cultural profile.")
    processing = await session.scalar(select(func.count()).select_from(TranslationSegment).where(
        TranslationSegment.job_id == job_id,
        TranslationSegment.status == "processing",
    )) or 0
    if processing:
        raise HTTPException(409, "Wait for the in-flight passage to finish before editing this translation.")
    if update_request.model_config_id is not None:
        await _ready_model(session, update_request.model_config_id)
        job.model_config_id = update_request.model_config_id
    if update_request.profile_id is not None:
        profile = await session.get(LocalizationProfile, update_request.profile_id)
        if profile is None or not profile.enabled:
            raise HTTPException(422, "Select an enabled localization profile")
        job.profile_id = update_request.profile_id
    await session.commit()
    return await load_translation_job(session, job_id)


async def delete_translation_job(session: AsyncSession, job_id: UUID) -> dict[str, str]:
    job = (await session.execute(select(TranslationJob).where(
        TranslationJob.id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status in ACTIVE_JOB_STATUSES:
        raise HTTPException(409, "Cancel this active translation before deleting it.")
    processing = await session.scalar(select(func.count()).select_from(TranslationSegment).where(
        TranslationSegment.job_id == job_id,
        TranslationSegment.status == "processing",
    )) or 0
    if processing:
        raise HTTPException(409, "Cancel the job and wait for the in-flight passage to finish before deleting it.")
    await session.execute(delete(TranslationJob).where(TranslationJob.id == job_id))
    await session.commit()
    return {"deleted_job_id": str(job_id)}


async def retry_failed_segments(session: AsyncSession, job_id: UUID) -> TranslationJobResult:
    job = await session.get(TranslationJob, job_id)
    if job is None:
        raise HTTPException(404, "Translation job not found")
    if job.status == "cancelled":
        raise HTTPException(409, "A cancelled translation cannot be retried")
    await session.execute(update(TranslationSegment).where(
        TranslationSegment.job_id == job_id, TranslationSegment.status.in_(("failed", "flagged")),
    ).values(status="pending", error_message=None, loss_flags=[]))
    job.status = "paused" if job.status == "paused" else ("running" if job.started_at else "pending")
    job.completed_at = None
    await session.commit()
    return await load_translation_job(session, job_id)


async def translated_book_text(session: AsyncSession, job_id: UUID) -> str:
    summary = await load_translation_job(session, job_id)
    if not summary.exportable:
        raise HTTPException(409, "The full translation is not ready; every source passage must be translated first")
    rows = list((await session.execute(select(TranslationSegment).where(
        TranslationSegment.job_id == job_id,
    ).order_by(TranslationSegment.section_order, TranslationSegment.chunk_index))).scalars().all())
    output = [summary.book_title, "Complete Roman Urdu translation", ""]
    section = None
    for row in rows:
        if row.section_id != section:
            section = row.section_id
            output.extend([row.section_title, "=" * len(row.section_title)])
        output.extend([row.translated_text or "", ""])
    return "\n".join(output).strip() + "\n"


async def loss_report_text(session: AsyncSession, job_id: UUID) -> str:
    summary = await load_translation_job(session, job_id)
    rows = list((await session.execute(select(TranslationSegment).where(
        TranslationSegment.job_id == job_id,
    ).order_by(TranslationSegment.section_order, TranslationSegment.chunk_index))).scalars().all())
    lines = [
        f"Translation coverage report: {summary.book_title}", f"Job: {summary.job_id}",
        f"Status: {summary.status}", f"Source passages: {summary.total_segments}",
        f"Completed cleanly: {summary.completed_segments}", f"Flagged for review: {summary.flagged_segments}",
        f"Failed: {summary.failed_segments}", f"Source coverage: {summary.source_coverage_percent:.2f}%",
        f"Source words/characters: {summary.source_words}/{summary.source_characters}",
        f"Translated words/characters: {summary.translated_words}/{summary.translated_characters}", "",
        "Important: this report measures one-to-one passage coverage, paragraph preservation, numeric-token preservation, output length anomalies, and provider truncation. No automated metric can prove perfect semantic equivalence; flagged passages require human review.", "",
        "PASSAGE AUDIT", "-------------",
    ]
    for row in rows:
        details = row.validation_details or {}
        flags = ", ".join(row.loss_flags or []) or "none"
        lines.append(
            f"{row.section_order:02d}.{row.chunk_index:02d} {row.chunk_id} | {row.status} | "
            f"source {row.source_words}w/{row.source_characters}c | translated {row.translated_words or 0}w/{row.translated_characters or 0}c | "
            f"ratio {details.get('length_ratio', 'n/a')} | flags: {flags}"
        )
    return "\n".join(lines) + "\n"
