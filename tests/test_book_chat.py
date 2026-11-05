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


def chunk(row: dict):
    return SimpleNamespace(
        id=row["id"], section_id=row["section_id"], section_order=row["section_order"],
        section_title=row["section_title"], display_title=row["display_title"],
        chunk_index=row["chunk_index"], text=row["text"],
        token_count_estimate=row["token_count_estimate"],
    )


@pytest.mark.asyncio
async def test_whole_book_chat_loads_every_passage_in_order(records: list[dict]) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    passages = await _passages(
        PassageSession([chunk(row) for row in ordered]),
        SimpleNamespace(scope="whole_book", section_id=None),
        "What is the complete argument?",
    )
    assert len(passages) == 108
    assert len({row.section_id for row in passages}) == 31
    assert passages[0].id.endswith("foreword-chunk-001")
    assert passages[-1].id.endswith("chapter-27-chunk-005")


@pytest.mark.asyncio
async def test_section_chat_loads_every_passage_in_section(records: list[dict]) -> None:
    expected = [chunk(row) for row in records if row["section_id"] == "chapter-21"]
    passages = await _passages(
        PassageSession(expected),
        SimpleNamespace(scope="section", section_id="chapter-21"),
        "Summarize this section",
    )
    assert [row.id for row in passages] == [row.id for row in expected]
    assert len(passages) == len(expected)


def test_chat_response_reports_complete_context() -> None:
    row = SimpleNamespace(
        id=uuid4(), role="assistant", content="Answer", status="completed",
        source_chunk_ids=[f"chunk-{index}" for index in range(108)],
        created_at=datetime.now(UTC), input_tokens=100, output_tokens=20,
        total_tokens=120, estimated_cost_usd=None,
    )
    result = _message(row, expected_chunk_count=108, context_section_count=31)
    assert result.context_complete is True
    assert result.context_chunk_count == result.expected_chunk_count == 108
    assert result.context_section_count == 31

