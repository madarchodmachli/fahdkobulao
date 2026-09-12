from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.domain.schemas import AdaptationRequest, RunResult
from app.services.generation import run_adaptation
from app.services.workflow import guarded_generation

router = APIRouter(tags=["generation"])


@router.post("/generate", response_model=RunResult)
async def generate(request: AdaptationRequest, session: AsyncSession = Depends(get_session), idempotency_key: str | None = Header(default=None)):
    return await guarded_generation(session, request, idempotency_key, "generate", 1, lambda: run_adaptation(session, request))
