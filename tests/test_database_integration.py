"""Runs ONLY against an explicitly supplied disposable PostgreSQL database."""
import os

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.models import Chunk
from app.services.ingestion import ingest_chunks, verify_ingestion
from app.services.localization import seed_profiles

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
async def test_all_application_tables_are_private(database):
    from app.db.base import Base
    tables = list(Base.metadata.tables) + ["workflow_requests", "generation_lease", "login_attempts", "alembic_version"]
    async with database() as session:
        rows = (await session.execute(text("SELECT relname,relrowsecurity FROM pg_class WHERE relnamespace='public'::regnamespace AND relname=ANY(:tables)"), {"tables": tables})).all()
        assert len(rows) == len(tables)
        assert all(row.relrowsecurity for row in rows)
