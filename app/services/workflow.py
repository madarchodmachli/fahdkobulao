"""Durable idempotency and one-at-a-time generation across serverless instances."""
from __future__ import annotations
from collections.abc import Awaitable, Callable
import hashlib
import json
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.db.models import LocalizationProfile, ModelConfig, Chunk
from app.services.llm_gateway import generation_parameters
from sqlalchemy import select


async def guarded_generation(session: AsyncSession, payload, idempotency_key: str | None, operation: str, model_count: int, perform: Callable[[], Awaitable]):
    key = idempotency_key or str(uuid4())
    if not 8 <= len(key) <= 200:
        raise HTTPException(422, "Idempotency-Key must contain 8 to 200 characters")
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    request_hash = hashlib.sha256((operation + payload.model_dump_json()).encode()).hexdigest()
    await session.execute(text("SELECT pg_advisory_xact_lock(682722)"))
    existing = (await session.execute(text("SELECT request_hash,status,response FROM workflow_requests WHERE request_key=:key"), {"key": key_hash})).mappings().first()
    if existing:
        await session.rollback()
        if existing["request_hash"] != request_hash:
            raise HTTPException(409, "Idempotency-Key was already used with a different request")
        if existing["response"] is not None:
            return existing["response"]
        raise HTTPException(409, "This request is pending or was interrupted. Check run history before submitting a new request.")
    profile = await session.get(LocalizationProfile, payload.profile_id)
    if profile is None or not profile.enabled:
        raise HTTPException(422, "Select an enabled localization profile")
    ids = payload.model_config_ids if operation == "compare" else [payload.model_config_id]
    for model_id in ids:
        model = await session.get(ModelConfig, model_id)
        if model is None or not model.enabled or not model.available or model.role != "generator":
            raise HTTPException(422, "Select an available generation model")
        try:
            generation_parameters(model.parameters)
        except (ValueError, TypeError):
            raise HTTPException(422, "Model parameters must be valid and the model must be confirmed as free-tier in free-only mode") from None
    if payload.target_mode == "section" and not await session.scalar(select(Chunk.id).where(Chunk.section_id == payload.section_id).limit(1)):
        raise HTTPException(422, "Select an existing source section")
    lease = await session.scalar(text("SELECT owner FROM generation_lease WHERE id=1 AND expires_at > now()"))
    if lease:
        await session.rollback()
        raise HTTPException(409, "An adaptation is already in progress. Wait for it to finish.")
    # Count reservations, not just successful outputs: provider failures consume quota too.
    requested_today = await session.scalar(text("SELECT coalesce(sum(model_count),0) FROM workflow_requests WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'")) or 0
    used_today = await session.scalar(text("SELECT count(*) FROM runs WHERE started_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'")) or 0
    if max(used_today, requested_today) + model_count > get_settings().daily_generation_limit:
        await session.rollback()
        raise HTTPException(429, "Daily generation limit reached. Reuse a saved adaptation or try again tomorrow.")
    await session.execute(text("INSERT INTO generation_lease(id,owner,expires_at) VALUES (1,:owner,now()+interval '5 minutes') ON CONFLICT(id) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at"), {"owner": key_hash})
    await session.execute(text("INSERT INTO workflow_requests(request_key,request_hash,status,model_count) VALUES (:key,:hash,'pending',:count)"), {"key": key_hash, "hash": request_hash, "count": model_count})
    await session.commit()
    try:
        result = await perform()
        response = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        await session.execute(text("UPDATE workflow_requests SET status='completed',response=CAST(:response AS jsonb) WHERE request_key=:key"), {"key": key_hash, "response": json.dumps(response)})
        await session.commit()
        return response
    except Exception:
        await session.rollback()
        await session.execute(text("UPDATE workflow_requests SET status='failed' WHERE request_key=:key"), {"key": key_hash})
        await session.commit()
        raise
    finally:
        await session.execute(text("DELETE FROM generation_lease WHERE id=1 AND owner=:owner"), {"owner": key_hash})
        await session.commit()
