from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdaptationProvenance, AppSetting, ChatMessage, ModelConfig, Run, TranslationSegment

DEFAULT_SETTINGS = {
    "english_ratio_threshold": 0.25,
    "maximum_consecutive_english_words": 5,
    "reviewer_enabled": False,
    "retrieval_dense_weight": 0.65,
    "retrieval_lexical_weight": 0.35,
    "maximum_context_chunks": 8,
    "maximum_context_tokens": 6000,
}
ACTIVE = ("started", "generating", "validating", "repairing")
FAILED = ("validation_failed", "provider_failed", "failed")


def compute_pass_rate(completed: int, validated: int) -> float:
    return completed / validated if validated else 0.0


async def seed_app_settings(session: AsyncSession) -> None:
    for key, value in DEFAULT_SETTINGS.items():
        if await session.get(AppSetting, key) is None:
            session.add(AppSetting(key=key, value=value))
    await session.commit()


async def usage_summary(session: AsyncSession) -> dict:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    row = (await session.execute(
        select(
            func.count(Run.id).filter(Run.started_at >= today).label("requests_today"),
            func.count(Run.id).filter(Run.status.in_(ACTIVE)).label("active_runs"),
            func.count(Run.id).filter(Run.status == "completed", Run.started_at >= today).label("completed_runs"),
            func.count(Run.id).filter(Run.status == "validation_failed", Run.started_at >= today).label("validation_failures"),
            func.count(Run.id).filter(Run.status == "provider_failed", Run.started_at >= today).label("provider_failures"),
            func.coalesce(func.sum(Run.total_tokens).filter(Run.started_at >= today), 0).label("total_tokens_today"),
            func.coalesce(func.sum(Run.estimated_cost_usd).filter(Run.started_at >= today), 0).label("estimated_cost_today"),
            func.avg(Run.latency_ms).filter(Run.status.in_(("completed",) + FAILED)).label("average_latency_ms"),
            func.count(Run.id).filter(Run.status == "completed").label("completed_total"),
            func.count(Run.id).filter(Run.status.in_(("completed", "validation_failed"))).label("validated_total"),
        )
    )).one()
    data = dict(row._mapping)
    translation = (await session.execute(select(
        func.count(TranslationSegment.id).filter(TranslationSegment.attempt_count > 0, TranslationSegment.updated_at >= today).label("calls"),
        func.coalesce(func.sum(TranslationSegment.total_tokens).filter(TranslationSegment.updated_at >= today), 0).label("tokens"),
        func.coalesce(func.sum(TranslationSegment.estimated_cost_usd).filter(TranslationSegment.updated_at >= today), 0).label("cost"),
    ))).one()
    chat = (await session.execute(select(
        func.count(ChatMessage.id).filter(ChatMessage.role == "assistant", ChatMessage.created_at >= today).label("calls"),
        func.coalesce(func.sum(ChatMessage.total_tokens).filter(ChatMessage.role == "assistant", ChatMessage.created_at >= today), 0).label("tokens"),
        func.coalesce(func.sum(ChatMessage.estimated_cost_usd).filter(ChatMessage.role == "assistant", ChatMessage.created_at >= today), 0).label("cost"),
    ))).one()
    validated = data.pop("validated_total") or 0
    completed = data.pop("completed_total") or 0
    data["roman_urdu_pass_rate"] = compute_pass_rate(completed, validated)
    data["adaptation_calls_today"] = int(data["requests_today"] or 0)
    data["translation_calls_today"] = int(translation.calls or 0)
    data["chat_calls_today"] = int(chat.calls or 0)
    data["requests_today"] = data["adaptation_calls_today"] + data["translation_calls_today"] + data["chat_calls_today"]
    data["total_tokens_today"] = int(data["total_tokens_today"] or 0) + int(translation.tokens or 0) + int(chat.tokens or 0)
    data["estimated_cost_today"] = float(data["estimated_cost_today"] or 0) + float(translation.cost or 0) + float(chat.cost or 0)
    data["average_latency_ms"] = float(data["average_latency_ms"] or 0)
    return data


async def usage_by_model(session: AsyncSession) -> list[dict]:
    rows = (await session.execute(
        select(
            ModelConfig.id.label("model_id"),
            ModelConfig.display_name.label("model_name"),
            func.count(Run.id).label("requests"),
            func.count(Run.id).filter(Run.status == "completed").label("completed"),
            func.count(Run.id).filter(Run.status.in_(FAILED)).label("failed"),
            func.coalesce(func.sum(Run.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(Run.output_tokens), 0).label("output_tokens"),
            func.coalesce(func.sum(Run.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.sum(Run.estimated_cost_usd), 0).label("estimated_cost_usd"),
            func.avg(Run.latency_ms).label("average_latency_ms"),
        )
        .outerjoin(Run, Run.model_config_id == ModelConfig.id)
        .group_by(ModelConfig.id, ModelConfig.display_name)
        .order_by(ModelConfig.priority)
    )).all()
    result = []
    for row in rows:
        data = dict(row._mapping)
        data["model_id"] = str(data["model_id"])
        data["estimated_cost_usd"] = float(data["estimated_cost_usd"] or 0)
        data["average_latency_ms"] = float(data["average_latency_ms"] or 0)
        result.append(data)
    return result


async def validation_summary(session: AsyncSession) -> dict:
    row = (await session.execute(select(
        func.count(Run.id).filter(Run.script_check_passed.is_(False)).label("script"),
        func.count(Run.id).filter(Run.english_ratio_passed.is_(False)).label("english_ratio"),
        func.count(Run.id).filter(Run.glossary_check_passed.is_(False)).label("glossary"),
        func.count(Run.id).filter(Run.structure_check_passed.is_(False)).label("structure"),
        func.count(Run.id).filter(Run.reviewer_check_passed.is_(False)).label("integrity_reviewer"),
    ))).one()
    return dict(row._mapping)


async def recent_runs(session: AsyncSession, limit: int = 25) -> list[dict]:
    rows = (await session.execute(
        select(Run, ModelConfig.display_name).outerjoin(ModelConfig, ModelConfig.id == Run.model_config_id).order_by(Run.started_at.desc()).limit(min(limit, 100))
    )).all()
    return [
        {
            "run_id": str(run.id), "started_at": run.started_at, "status": run.status,
            "model_name": name, "profile_id": run.profile_id, "target_mode": run.target_mode,
            "latency_ms": run.latency_ms, "total_tokens": run.total_tokens,
            "estimated_cost_usd": float(run.estimated_cost_usd) if run.estimated_cost_usd is not None else None,
        }
        for run, name in rows
    ]
