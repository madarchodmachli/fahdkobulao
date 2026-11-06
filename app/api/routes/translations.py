from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.domain.schemas import TranslationCreate, TranslationJobResult, TranslationJobUpdate
from app.services.translations import (
    cancel_translation_job, create_translation_job, delete_translation_job, list_translation_jobs,
    load_translation_job, loss_report_text, pause_translation_job, process_next_segment,
    resume_translation_job, retry_failed_segments, translated_book_text, update_translation_job,
)

router = APIRouter(prefix="/translations", tags=["translations"])


@router.post("", response_model=TranslationJobResult)
async def create(request: TranslationCreate, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await create_translation_job(session, request)


@router.get("", response_model=list[TranslationJobResult])
async def jobs(session: AsyncSession = Depends(get_session)) -> list[TranslationJobResult]:
    return await list_translation_jobs(session)


@router.get("/{job_id}", response_model=TranslationJobResult)
async def job(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await load_translation_job(session, job_id)


@router.patch("/{job_id}", response_model=TranslationJobResult)
async def update_job(
    job_id: UUID,
    request: TranslationJobUpdate,
    session: AsyncSession = Depends(get_session),
) -> TranslationJobResult:
    return await update_translation_job(session, job_id, request)


@router.delete("/{job_id}")
async def delete_job(job_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    return await delete_translation_job(session, job_id)


@router.post("/{job_id}/next", response_model=TranslationJobResult)
async def next_segment(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await process_next_segment(session, job_id)


@router.post("/{job_id}/pause", response_model=TranslationJobResult)
async def pause(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await pause_translation_job(session, job_id)


@router.post("/{job_id}/resume", response_model=TranslationJobResult)
async def resume(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await resume_translation_job(session, job_id)


@router.post("/{job_id}/cancel", response_model=TranslationJobResult)
async def cancel(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await cancel_translation_job(session, job_id)


@router.post("/{job_id}/retry", response_model=TranslationJobResult)
async def retry(job_id: UUID, session: AsyncSession = Depends(get_session)) -> TranslationJobResult:
    return await retry_failed_segments(session, job_id)


@router.get("/{job_id}/export.txt")
async def export_translation(job_id: UUID, session: AsyncSession = Depends(get_session)) -> Response:
    body = await translated_book_text(session, job_id)
    return Response(body, media_type="text/plain; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="roman-urdu-book-{job_id}.txt"',
    })


@router.get("/{job_id}/loss-report.txt")
async def export_loss_report(job_id: UUID, session: AsyncSession = Depends(get_session)) -> Response:
    body = await loss_report_text(session, job_id)
    return Response(body, media_type="text/plain; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="translation-coverage-{job_id}.txt"',
    })
