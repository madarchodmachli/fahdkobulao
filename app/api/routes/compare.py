from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.domain.schemas import CompareRequest, CompareResult
from app.services.generation import compare_models
from app.services.workflow import guarded_generation

router = APIRouter(tags=["comparison"])


@router.post("/compare", response_model=CompareResult)
async def compare(request: CompareRequest, session: AsyncSession = Depends(get_session), idempotency_key: str | None = Header(default=None)):
    return await guarded_generation(session, request, idempotency_key, "compare", len(request.model_config_ids), lambda: compare_models(session, request))
