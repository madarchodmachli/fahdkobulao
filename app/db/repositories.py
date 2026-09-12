from __future__ import annotations

from uuid import UUID

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Chunk, ModelConfig, Run
from app.domain.schemas import SectionResult


async def corpus_summary(session: AsyncSession) -> dict:
    first = (await session.execute(select(Chunk).order_by(Chunk.section_order, Chunk.chunk_index).limit(1))).scalar_one_or_none()
    last = (await session.execute(select(Chunk).order_by(Chunk.section_order.desc(), Chunk.chunk_index.desc()).limit(1))).scalar_one_or_none()
    chunks = await session.scalar(select(func.count()).select_from(Chunk)) or 0
    sections = await session.scalar(select(func.count(distinct(Chunk.section_id)))) or 0
    chapters = await session.scalar(select(func.count(distinct(Chunk.chapter_number))).where(Chunk.chapter_number.is_not(None))) or 0
    previous_links = await session.scalar(select(func.count()).select_from(Chunk).where(Chunk.previous_chunk_id.is_not(None))) or 0
    next_links = await session.scalar(select(func.count()).select_from(Chunk).where(Chunk.next_chunk_id.is_not(None))) or 0
    embedded = await session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_not(None))) or 0
    return {
        "book_title": first.book_title if first else None,
        "author": first.author if first else None,
        "source_hash": first.source_sha256 if first else None,
        "sections": sections,
        "chapters": chapters,
        "chunks": chunks,
        "first_chunk_id": first.id if first else None,
        "last_chunk_id": last.id if last else None,
        "chain_valid": chunks == 108 and previous_links == 107 and next_links == 107,
        "dense_retrieval_enabled": get_settings().enable_dense_retrieval,
        "embedding_coverage": {"embedded": embedded, "total": chunks},
    }


async def list_sections(session: AsyncSession) -> list[SectionResult]:
    rows = (await session.execute(
        select(
            Chunk.section_id,
            Chunk.section_order,
            Chunk.display_title,
            Chunk.section_type,
            Chunk.chapter_number,
            func.min(Chunk.page_start).label("page_start"),
            func.max(Chunk.page_end).label("page_end"),
            func.count(Chunk.id).label("chunk_count"),
        )
        .group_by(Chunk.section_id, Chunk.section_order, Chunk.display_title, Chunk.section_type, Chunk.chapter_number)
        .order_by(Chunk.section_order)
    )).all()
    return [SectionResult.model_validate(row._mapping) for row in rows]


async def list_runs(
    session: AsyncSession,
    *,
    status: str | None = None,
    model_config_id: UUID | None = None,
    profile_id: str | None = None,
    comparison_group_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Run]:
    stmt = select(Run)
    if status:
        stmt = stmt.where(Run.status == status)
    if model_config_id:
        stmt = stmt.where(Run.model_config_id == model_config_id)
    if profile_id:
        stmt = stmt.where(Run.profile_id == profile_id)
    if comparison_group_id:
        stmt = stmt.where(Run.comparison_group_id == comparison_group_id)
    return list((await session.execute(stmt.order_by(Run.started_at.desc()).limit(min(limit, 200)).offset(offset))).scalars().all())

