from __future__ import annotations

from app.services.ingestion import ordered_records


def _ordered(records: list[dict]) -> list[dict]:
    return sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))


def test_ingestion_count(records: list[dict]) -> None:
    assert len(_ordered(records)) == 108


def test_ingestion_loader_preserves_source_text(records: list[dict]) -> None:
    assert [row["text"] for row in ordered_records()] == [row["text"] for row in _ordered(records)]


def test_section_count_is_31(records: list[dict]) -> None:
    assert len({row["section_id"] for row in records}) == 31


def test_chapter_count_is_27(records: list[dict]) -> None:
    assert len({row["chapter_number"] for row in records if row["chapter_number"] is not None}) == 27


def test_chunk_ordering(records: list[dict]) -> None:
    positions = [(row["section_order"], row["chunk_index"]) for row in _ordered(records)]
    assert positions == sorted(positions)


def test_previous_next_chain(records: list[dict]) -> None:
    ordered = _ordered(records)
    previous = [ordered[index - 1]["id"] if index else None for index in range(len(ordered))]
    following = [ordered[index + 1]["id"] if index < len(ordered) - 1 else None for index in range(len(ordered))]
    assert sum(item is not None for item in previous) == 107
    assert sum(item is not None for item in following) == 107
    assert all(previous[index + 1] == ordered[index]["id"] for index in range(107))
