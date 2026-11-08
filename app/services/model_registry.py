from __future__ import annotations

import os
from dotenv import dotenv_values
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import ModelConfig
from app.services.asset_loader import load_yaml


def environment_value(name: str) -> str:
    # Local setup reads .env too; hosted environment variables always take precedence.
    return (os.environ.get(name, dotenv_values(".env").get(name, "")) or "").strip()


async def seed_models(session: AsyncSession) -> None:
    source = load_yaml(get_settings().models_config_path)
    configured_keys = {item["config_key"] for item in source.get("models", [])}
    for item in source.get("models", []):
        model_id = environment_value(item["litellm_model_env"])
        key_available = bool(environment_value(item["api_key_env"]))
        model = (await session.execute(select(ModelConfig).where(ModelConfig.config_key == item["config_key"]))).scalar_one_or_none()
        values = {
            "display_name": item["display_name"],
            "litellm_model": model_id,
            "provider": model_id.split("/", 1)[0] if "/" in model_id else None,
            "api_key_env": item["api_key_env"],
            "api_base_env": item.get("api_base_env"),
            "role": item.get("role", "generator"),
            "parameters": item.get("parameters", {}),
            "priority": item.get("priority", 100),
            "enabled": item.get("enabled", True),
            "available": bool(model_id and key_available and item.get("enabled", True)),
        }
        if model is None:
            session.add(ModelConfig(config_key=item["config_key"], **values))
        else:
            # Environment changes refresh credentials and routing; operator edits survive bootstraps.
            for key in ("litellm_model", "provider", "api_key_env", "api_base_env"):
                value = values[key]
                setattr(model, key, value)
            model.available = bool(model_id and key_available and model.enabled)
    stale = (await session.execute(select(ModelConfig).where(
        ModelConfig.config_key.not_in(configured_keys)
    ))).scalars().all()
    for model in stale:
        model.enabled = False
        model.available = False
    await session.commit()


async def get_model(session: AsyncSession, model_id: UUID, require_available: bool = True) -> ModelConfig:
    model = await session.get(ModelConfig, model_id)
    if model is None:
        raise ValueError(f"Unknown model configuration: {model_id}")
    if require_available and (not model.enabled or not model.available):
        raise ValueError(f"Model is unavailable: {model.display_name}")
    return model


def resolve_credentials(model: ModelConfig) -> tuple[str, str | None]:
    api_key = environment_value(model.api_key_env)
    api_base = environment_value(model.api_base_env) if model.api_base_env else ""
    if not model.litellm_model or not api_key:
        raise ValueError(f"Credentials are unavailable for {model.display_name}")
    return api_key, api_base or None
