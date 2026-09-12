from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk
from app.services.asset_loader import load_jsonl

SOURCE_COLUMNS = (
    "id", "book_id", "book_title", "author", "section_id", "section_order", "section_type",
    "section_title", "display_title", "chapter_number", "part_number", "part_title",
    "part_heading_explicit", "chunk_index", "chunk_count", "page_start", "page_end", "source_pages",
    "word_count", "token_count_estimate", "text", "embedding_text", "source_file", "source_sha256",
    "document_path",
)


def ordered_records(path: str | Path | None = None) -> list[dict[str, Any]]:
    return sorted(load_jsonl(path), key=lambda row: (row["section_order"], row["chunk_index"]))


async def ingest_chunks(session: AsyncSession, path: str | Path | None = None) -> dict[str, Any]:
    records = ordered_records(path)
    existing_rows = (await session.execute(select(Chunk.id, Chunk.text))).all()
    existing = {row.id: row.text for row in existing_rows}
    for record in records:
        if record["id"] in existing and existing[record["id"]] != record["text"]:
            raise ValueError(f"Refusing to alter immutable source text for {record['id']}")
        values = {name: record.get(name) for name in SOURCE_COLUMNS}
        values["content_hash"] = hashlib.sha256(record["text"].encode("utf-8")).hexdigest()
        known = set(SOURCE_COLUMNS)
        values["metadata"] = {key: value for key, value in record.items() if key not in known}
        values["previous_chunk_id"] = None
        values["next_chunk_id"] = None
        stmt = insert(Chunk.__table__).values(**values)
        mutable = {
            name: getattr(stmt.excluded, name)
            for name in SOURCE_COLUMNS
            if name not in {"id", "text", "embedding_text"}
        }
        mutable.update(content_hash=stmt.excluded.content_hash, metadata=stmt.excluded.metadata)
        await session.execute(stmt.on_conflict_do_update(index_elements=[Chunk.id], set_=mutable))
    await session.flush()
    for index, record in enumerate(records):
        previous_id = records[index - 1]["id"] if index else None
        next_id = records[index + 1]["id"] if index < len(records) - 1 else None
        await session.execute(
            update(Chunk).where(Chunk.id == record["id"]).values(previous_chunk_id=previous_id, next_chunk_id=next_id)
        )
    await session.commit()
    return await verify_ingestion(session, records)


async def verify_ingestion(session: AsyncSession, records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    records = records or ordered_records()
    rows = (await session.execute(select(Chunk).order_by(Chunk.section_order, Chunk.chunk_index))).scalars().all()
    if len(rows) != 108:
        raise ValueError(f"Expected 108 database chunks, found {len(rows)}")
    if len({row.id for row in rows}) != 108:
        raise ValueError("Database chunk IDs are not unique")
    if len({row.section_id for row in rows}) != 31:
        raise ValueError("Database must contain 31 sections")
    if len({row.chapter_number for row in rows if row.chapter_number is not None}) != 27:
        raise ValueError("Database must contain 27 chapters")
    source_by_id = {row["id"]: row["text"] for row in records}
    for index, row in enumerate(rows):
        expected_previous = rows[index - 1].id if index else None
        expected_next = rows[index + 1].id if index < len(rows) - 1 else None
        if row.previous_chunk_id != expected_previous or row.next_chunk_id != expected_next:
            raise ValueError(f"Broken chunk chain at {row.id}")
        if source_by_id.get(row.id) != row.text:
            raise ValueError(f"Source text mismatch at {row.id}")
    sections: dict[str, list[int]] = {}
    for row in rows:
        sections.setdefault(row.section_id, []).append(row.chunk_index)
    for section_id, indexes in sections.items():
        if indexes != list(range(1, len(indexes) + 1)):
            raise ValueError(f"Non-contiguous indexes in {section_id}")
    return {
        "chunks": len(rows), "sections": len(sections), "chapters": 27,
        "first_chunk_id": rows[0].id, "last_chunk_id": rows[-1].id,
        "previous_links": sum(row.previous_chunk_id is not None for row in rows),
        "next_links": sum(row.next_chunk_id is not None for row in rows),
        "chain_valid": True,
    }


async def ingest_if_empty(session: AsyncSession) -> bool:
    count = await session.scalar(select(func.count()).select_from(Chunk))
    if count:
        return False
    await ingest_chunks(session)
    return True
