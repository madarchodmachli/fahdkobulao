from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.schemas import ContextPack, LocalizationProfileData, RomanUrduGlossary, SourcePassage

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data/source/talking_to_men_rag/rag/chunks.jsonl"


@pytest.fixture(scope="session")
def records() -> list[dict]:
    with CHUNKS.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@pytest.fixture
def context(records: list[dict]) -> ContextPack:
    row = records[0]
    passage = SourcePassage(
        chunk_id=row["id"], section_id=row["section_id"], section_order=row["section_order"],
        section_title=row["display_title"], chunk_index=row["chunk_index"], page_start=row["page_start"],
        page_end=row["page_end"], text=row["text"], retrieval_reason="target_section", retrieval_score=1.0,
        is_target=True,
    )
    profile = LocalizationProfileData(
        id="NEUTRAL_ROMAN_URDU", name="Neutral Roman Urdu", rules={"script": "latin"},
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    glossary = RomanUrduGlossary(
        variant_to_canonical={"nahi": "nahin"},
        approved_technical_terms=["anxiety"],
        settings={"english_ratio_threshold": 0.25, "maximum_consecutive_english_words": 5},
    )
    return ContextPack(
        target_mode="section", target_section_id=row["section_id"], target_title=row["display_title"],
        source_passages=[passage], localization_profile=profile, glossary=glossary,
        context_hash="fixture-hash", retrieval_mode="section_ordered",
    )


@pytest.fixture
def memory_database(context, monkeypatch):
    from tests.memory_session import MemoryDatabase
    database = MemoryDatabase(context)
    async def model(_session, _id, require_available=True):
        assert _id == database.model.id
        return database.model
    monkeypatch.setattr("app.services.generation.get_model", model)
    return database
