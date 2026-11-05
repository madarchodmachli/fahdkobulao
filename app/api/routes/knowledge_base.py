from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.services.knowledge_base import knowledge_base

router = APIRouter(prefix="/knowledge-base", tags=["knowledge base"])


@router.get("")
async def overview(session: AsyncSession = Depends(get_session)) -> dict:
    return await knowledge_base(session)

