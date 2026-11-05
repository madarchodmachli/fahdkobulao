from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.core.config import get_settings
from app.db.models import AppSetting
from app.services.asset_loader import load_glossary
from app.domain.schemas import RomanUrduGlossary

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    values: dict[str, Any]


class GlossaryUpdate(BaseModel):
    glossary: RomanUrduGlossary


@router.get("")
async def settings(session: AsyncSession = Depends(get_session)) -> dict:
    rows = (await session.execute(select(AppSetting).order_by(AppSetting.key))).scalars().all()
    config = get_settings()
    return {
        "values": {row.key: row.value for row in rows},
        "glossary": next((row.value for row in rows if row.key == "glossary"), load_glossary().model_dump()),
        "dense_retrieval_enabled": config.enable_dense_retrieval,
        "embedding_model_configured": bool(config.embedding_litellm_model and config.embedding_api_key),
        "free_only_mode": config.free_only_mode,
    }


@router.put("")
async def update_settings(update: SettingsUpdate, session: AsyncSession = Depends(get_session)) -> dict:
    for key, value in update.values.items():
        if key == "english_ratio_threshold":
            valid = type(value) in (int, float) and 0 <= value <= 1
        elif key == "maximum_consecutive_english_words":
            valid = type(value) is int and 0 <= value <= 50
        elif key == "reviewer_enabled":
            valid = type(value) is bool
        else:
            valid = False
        if not valid:
            raise HTTPException(422, "Only valid language-check limits and the integrity-reviewer switch may be updated")
    for key, value in update.values.items():
        row = await session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return {"values": update.values}


@router.put("/glossary")
async def update_glossary(update: GlossaryUpdate, session: AsyncSession = Depends(get_session)) -> dict:
    row = await session.get(AppSetting, "glossary")
    if row is None:
        session.add(AppSetting(key="glossary", value=update.glossary.model_dump()))
    else:
        row.value = update.glossary.model_dump()
    await session.commit()
    return {"glossary": update.glossary.model_dump()}
