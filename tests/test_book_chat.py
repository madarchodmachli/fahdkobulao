from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.book_chat import _message, _passages


class ScalarRows:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)


class PassageSession:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, _statement):
        return ScalarRows(self.rows)


def chunk(identifier: str, section: str, order: int, index: int):
    return SimpleNamespace(
        id=identifier,
        section_id=section,
        section_order=order,
        chunk_index=index,
        token_count_estimate=10,
        text=f"Source {identifier}",
    )


@pytest.mark.asyncio
async def test_whole_book_mode_supplies_every_passage() -> None:
    rows = [chunk("a", "one", 1, 0), chunk("b", "one", 1, 1), chunk("c", "two", 2, 0)]
    thread = SimpleNamespace(scope="whole_book", section_id=None)
    passages = await _passages(PassageSession(rows), thread, "Summarize the whole book")
    assert [row.id for row in passages] == ["a", "b", "c"]


@pytest.mark.asyncio
async def test_section_mode_supplies_complete_selected_section_result() -> None:
    rows = [chunk("b", "chapter-two", 2, 0), chunk("c", "chapter-two", 2, 1)]
    thread = SimpleNamespace(scope="section", section_id="chapter-two")
    passages = await _passages(PassageSession(rows), thread, "Explain this chapter")
    assert [row.id for row in passages] == ["b", "c"]


def test_message_reports_complete_context_coverage() -> None:
    row = SimpleNamespace(
        id=uuid4(),
        role="assistant",
        content="Grounded answer",
        status="completed",
        source_chunk_ids=["a", "b", "c"],
        created_at=datetime.now(UTC),
        input_tokens=100,
        output_tokens=20,
        total_tokens=120,
        estimated_cost_usd=None,
    )
    result = _message(row, expected_chunk_count=3, context_section_count=2)
    assert result.context_complete is True
    assert result.context_chunk_count == 3
    assert result.expected_chunk_count == 3
    assert result.context_section_count == 2
