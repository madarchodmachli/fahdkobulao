from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdaptationProvenance
from app.domain.schemas import GeneratedAdaptation


async def persist_provenance(session: AsyncSession, run_id: UUID, generated: GeneratedAdaptation) -> None:
    await session.execute(delete(AdaptationProvenance).where(AdaptationProvenance.run_id == run_id))
    for index, paragraph in enumerate(generated.paragraphs):
        session.add(AdaptationProvenance(
            run_id=run_id,
            paragraph_index=index,
            paragraph_text=paragraph.text,
            source_chunk_ids=paragraph.source_chunk_ids,
            transformation_type=paragraph.transformation_type,
        ))

