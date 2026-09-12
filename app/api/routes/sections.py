from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.repositories import list_sections
from app.domain.schemas import SectionResult

router = APIRouter(tags=["sections"])


@router.get("/sections", response_model=list[SectionResult])
async def sections(session: AsyncSession = Depends(get_session)) -> list[SectionResult]:
    return await list_sections(session)

