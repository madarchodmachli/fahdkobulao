"""Runs ONLY against an explicitly supplied disposable PostgreSQL database."""
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.models import Chunk, ModelConfig, Run
from app.domain.schemas import AdaptationRequest, LLMResult
from app.services.generation import load_run_result, run_adaptation
from app.services.ingestion import ingest_chunks, verify_ingestion
from app.services.localization import seed_profiles
from app.services.usage import seed_app_settings
from app.services.workflow import guarded_generation
from tests.test_generation import roman_candidate

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def database():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set: real PostgreSQL verification has not run")
    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_actual_ingestion_is_idempotent_and_source_preserved(database, records):
    async with database() as session:
        first = await ingest_chunks(session)
        second = await ingest_chunks(session)
        assert first == second
    async with database() as session:
        assert (await verify_ingestion(session))["chain_valid"]
        stored = (await session.execute(select(Chunk).order_by(Chunk.section_order, Chunk.chunk_index))).scalars().all()
        assert {row.id: row.text for row in stored} == {row["id"]: row["text"] for row in records}


@pytest.mark.asyncio
async def test_actual_saved_run_and_idempotent_retry(database, context, monkeypatch):
    async with database() as session:
        await seed_profiles(session)
        await seed_app_settings(session)
        await ingest_chunks(session)
        model = ModelConfig(config_key="integration-" + uuid4().hex, display_name="Integration fake provider",
                            litellm_model="test/model", api_key_env="NO_LIVE_KEY", role="generator",
                            available=True, enabled=True, parameters={"free_tier": True})
        session.add(model)
        await session.commit()
        request = AdaptationRequest(target_mode="section", section_id=context.target_section_id,
                                    profile_id=context.localization_profile.id, model_config_id=model.id)
        calls = 0
        async def fake_provider(_model, _messages):
            nonlocal calls
            calls += 1
            return LLMResult(text=roman_candidate(context.source_passages[0].chunk_id), model="test", total_tokens=42)
        monkeypatch.setattr("app.services.generation.gateway.generate", fake_provider)
        key = uuid4().hex
        async def perform():
            return await run_adaptation(session, request, fixed_context=context)
        first = await guarded_generation(session, request, key, "generate", 1, perform)
        second = await guarded_generation(session, request, key, "generate", 1, perform)
        assert first == second and calls == 1
        assert first["status"] == "completed"
    # New session and connection: this is a persistence check, not an ORM cache assertion.
    async with database() as session:
        from uuid import UUID
        saved = await load_run_result(session, UUID(first["run_id"]))
        assert saved.exportable and saved.usage.total_tokens == 42
        assert saved.provenance[0].source_chunk_ids == [context.source_passages[0].chunk_id]
        assert await session.scalar(text("SELECT count(*) FROM generation_lease")) == 0


@pytest.mark.asyncio
async def test_all_application_tables_are_private(database):
    from app.db.base import Base
    tables = list(Base.metadata.tables) + ["workflow_requests", "generation_lease", "login_attempts", "alembic_version"]
    async with database() as session:
        rows = (await session.execute(text("SELECT relname,relrowsecurity FROM pg_class WHERE relnamespace='public'::regnamespace AND relname=ANY(:tables)"), {"tables": tables})).all()
        assert len(rows) == len(tables)
        assert all(row.relrowsecurity for row in rows)
