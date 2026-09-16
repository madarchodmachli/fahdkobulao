from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.models import Chunk
from app.db.repositories import list_sections
from app.domain.schemas import PassageResult, SectionResult

router = APIRouter(tags=["sections"])


@router.get("/sections", response_model=list[SectionResult])
async def sections(session: AsyncSession = Depends(get_session)) -> list[SectionResult]:
    return await list_sections(session)


@router.get("/sections/{section_id}/passages", response_model=list[PassageResult])
async def section_passages(section_id: str, session: AsyncSession = Depends(get_session)) -> list[PassageResult]:
    rows = list((await session.execute(select(Chunk).where(
        Chunk.section_id == section_id,
    ).order_by(Chunk.chunk_index))).scalars().all())
    if not rows:
        raise HTTPException(404, "Section not found")
    return [PassageResult(
        chunk_id=row.id, section_id=row.section_id,
        section_title=row.display_title or row.section_title or row.section_id,
        chunk_index=row.chunk_index, page_start=row.page_start, page_end=row.page_end, text=row.text,
    ) for row in rows]
