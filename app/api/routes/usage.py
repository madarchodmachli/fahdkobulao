from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.services.usage import recent_runs, usage_by_model, usage_summary, validation_summary

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/summary")
async def summary(session: AsyncSession = Depends(get_session)) -> dict:
    return await usage_summary(session)


@router.get("/by-model")
async def by_model(session: AsyncSession = Depends(get_session)) -> list[dict]:
    return await usage_by_model(session)


@router.get("/validation")
async def validation(session: AsyncSession = Depends(get_session)) -> dict:
    return await validation_summary(session)


@router.get("/recent-runs")
async def recent(limit: int = Query(25, ge=1, le=100), session: AsyncSession = Depends(get_session)) -> list[dict]:
    return await recent_runs(session, limit)

