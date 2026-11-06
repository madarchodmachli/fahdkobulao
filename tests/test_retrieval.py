from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services import retrieval


class ScalarResult:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class FakeSession:
    def __init__(self, results):
        self.results = list(results)

    async def execute(self, _statement):
        return ScalarResult(self.results.pop(0))

    async def get(self, _model, _key):
        return None


def as_chunk(row: dict, previous: str | None = None, following: str | None = None):
    return SimpleNamespace(
        id=row["id"], section_id=row["section_id"], section_order=row["section_order"],
        section_title=row["section_title"], display_title=row["display_title"], chunk_index=row["chunk_index"],
        page_start=row["page_start"], page_end=row["page_end"], text=row["text"],
        previous_chunk_id=previous, next_chunk_id=following,
    )


@pytest.mark.asyncio
async def test_section_mode_returns_all_target_chunks(records: list[dict]) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    target_indexes = [index for index, row in enumerate(ordered) if row["section_id"] == "chapter-01"]
    target = [as_chunk(ordered[index], ordered[index - 1]["id"], ordered[index + 1]["id"]) for index in target_indexes]
    previous = as_chunk(ordered[target_indexes[0] - 1])
    following = as_chunk(ordered[target_indexes[-1] + 1])
    passages = await retrieval.retrieve_section(FakeSession([target]), "chapter-01")
    assert [item.chunk_id for item in passages if item.is_target] == [item.id for item in target]
    assert len(passages) == len(target)
    assert previous.id not in [item.chunk_id for item in passages]
    assert following.id not in [item.chunk_id for item in passages]


@pytest.mark.asyncio
async def test_section_mode_preserves_order(records: list[dict]) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    indexes = [index for index, row in enumerate(ordered) if row["section_id"] == "chapter-01"]
    target = [as_chunk(ordered[index], ordered[index - 1]["id"], ordered[index + 1]["id"]) for index in indexes]
    passages = await retrieval.retrieve_section(FakeSession([target]), "chapter-01")
    assert [(item.section_order, item.chunk_index) for item in passages] == sorted((item.section_order, item.chunk_index) for item in passages)


@pytest.mark.asyncio
async def test_section_mode_never_imports_adjacent_sections(records: list[dict]) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    index = next(index for index, row in enumerate(ordered) if row["section_id"] == "foreword")
    target = [as_chunk(ordered[index], None, ordered[index + 1]["id"])]
    passages = await retrieval.retrieve_section(FakeSession([target]), "foreword")
    assert [item.retrieval_reason for item in passages] == ["target_section"]


@pytest.mark.asyncio
async def test_scenario_retrieval_returns_ordered_context(records: list[dict], monkeypatch) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    chunks = [as_chunk(row, ordered[index - 1]["id"] if index else None, ordered[index + 1]["id"] if index < 107 else None) for index, row in enumerate(ordered)]
    primary = [(chunks[index], 1.0 - offset * 0.1) for offset, index in enumerate((10, 20, 30, 40))]
    async def fake_lexical(_session, _query):
        return primary
    monkeypatch.setattr(retrieval, "_lexical_candidates", fake_lexical)
    passages, mode = await retrieval.retrieve_scenario(FakeSession([chunks, chunks, chunks, chunks]), "silence and trust")
    assert mode == "lexical"
    assert [(item.section_order, item.chunk_index) for item in passages] == sorted((item.section_order, item.chunk_index) for item in passages)


@pytest.mark.asyncio
async def test_lexical_fallback_without_embeddings(records: list[dict], monkeypatch) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    chunks = [as_chunk(row, ordered[index - 1]["id"] if index else None, ordered[index + 1]["id"] if index < 107 else None) for index, row in enumerate(ordered)]
    async def fake_lexical(_session, _query):
        return [(chunks[5], 1.0)]
    monkeypatch.setattr(retrieval, "_lexical_candidates", fake_lexical)
    passages, mode = await retrieval.retrieve_scenario(FakeSession([chunks]), "distance")
    assert mode == "lexical"
    assert passages


@pytest.mark.asyncio
async def test_context_is_capped_at_eight_chunks(records: list[dict], monkeypatch) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    chunks = [as_chunk(row, ordered[index - 1]["id"] if index else None, ordered[index + 1]["id"] if index < 107 else None) for index, row in enumerate(ordered)]
    async def fake_lexical(_session, _query):
        return [(chunks[index], 1.0 - offset * 0.1) for offset, index in enumerate((10, 30, 50, 70))]
    monkeypatch.setattr(retrieval, "_lexical_candidates", fake_lexical)
    passages, _ = await retrieval.retrieve_scenario(FakeSession([chunks, chunks, chunks, chunks]), "scenario")
    assert len(passages) <= 8
