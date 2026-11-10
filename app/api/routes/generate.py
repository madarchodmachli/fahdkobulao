from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.models import Run
from app.domain.schemas import AdaptationRequest, AdaptationRevisionRequest, RunResult
from app.services.generation import revise_adaptation, run_adaptation
from app.services.workflow import guarded_generation

router = APIRouter(tags=["generation"])


@router.post("/generate", response_model=RunResult)
async def generate(request: AdaptationRequest, session: AsyncSession = Depends(get_session), idempotency_key: str | None = Header(default=None)):
    return await guarded_generation(session, request, idempotency_key, "generate", 1, lambda: run_adaptation(session, request))


@router.post("/adaptations/{run_id}/revise", response_model=RunResult)
async def revise(
    run_id: UUID,
    request: AdaptationRevisionRequest,
    session: AsyncSession = Depends(get_session),
    idempotency_key: str | None = Header(default=None),
):
    try:
        source = await session.get(Run, run_id)
        if source is None or not source.target_section_id or not source.model_config_id:
            raise ValueError("Adaptation not found")
        guard_payload = AdaptationRequest(
            section_id=source.target_section_id,
            profile_id=source.profile_id or "NEUTRAL_ROMAN_URDU",
            model_config_id=source.model_config_id,
        )
        return await guarded_generation(
            session,
            guard_payload,
            idempotency_key,
            f"revise:{run_id}:{request.instruction}",
            1,
            lambda: revise_adaptation(session, run_id, request),
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None
