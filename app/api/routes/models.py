from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.models import ModelConfig
from app.domain.schemas import ModelResult, ModelUpdate
from app.services.model_registry import get_model
from app.services.model_registry import seed_models
from app.services.model_registry import resolve_credentials

router = APIRouter(prefix="/models", tags=["models"])


def _results(rows) -> list[ModelResult]:
    return [ModelResult.model_validate(row) for row in rows]


@router.get("", response_model=list[ModelResult])
async def models(session: AsyncSession = Depends(get_session)) -> list[ModelResult]:
    rows = (await session.execute(select(ModelConfig).order_by(ModelConfig.priority))).scalars().all()
    return _results(rows)


@router.post("/sync", response_model=list[ModelResult])
async def sync_models(session: AsyncSession = Depends(get_session)) -> list[ModelResult]:
    """Refresh server-only model IDs and credential availability from the deployment environment."""
    await seed_models(session)
    rows = (await session.execute(select(ModelConfig).order_by(ModelConfig.priority))).scalars().all()
    return _results(rows)


@router.post("/{model_id}/test")
async def test_model(model_id: UUID, session: AsyncSession = Depends(get_session)) -> dict:
    model = await get_model(session, model_id, require_available=False)
    if not model.litellm_model:
        return {"available": False, "latency_ms": 0, "error": "Model ID is not configured"}
    try:
        resolve_credentials(model)
        result = {"available": True, "latency_ms": 0, "error": None}
    except ValueError as exc:
        result = {"available": False, "latency_ms": 0, "error": str(exc)}
    model.available = result["available"]
    model.last_tested_at = datetime.now(UTC)
    model.last_test_error = result["error"]
    await session.commit()
    return result


@router.put("/{model_id}", response_model=ModelResult)
async def update_model(model_id: UUID, update: ModelUpdate, session: AsyncSession = Depends(get_session)) -> ModelResult:
    model = await session.get(ModelConfig, model_id)
    if model is None:
        raise HTTPException(404, "Model configuration not found")
    for key, value in update.model_dump(exclude_unset=True).items():
        setattr(model, key, value)
    await session.commit()
    await session.refresh(model)
    return ModelResult.model_validate(model)
