from fastapi import APIRouter, Depends, HTTPException
from app.core.config import get_settings
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.repositories import corpus_summary
from app.services.ingestion import ingest_chunks

router = APIRouter(prefix="/corpus", tags=["corpus"])


@router.post("/ingest")
async def ingest(session: AsyncSession = Depends(get_session)) -> dict:
    if get_settings().cloud_mode:
        raise HTTPException(409, "Cloud ingestion runs once from the trusted setup command: python -m scripts.ingest")
    return await ingest_chunks(session)


@router.get("/summary")
async def summary(session: AsyncSession = Depends(get_session)) -> dict:
    return await corpus_summary(session)
