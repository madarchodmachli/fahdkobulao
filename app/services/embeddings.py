from __future__ import annotations

from collections.abc import Sequence
import asyncio
import math

from litellm import aembedding
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Chunk


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    settings = get_settings()
    if not settings.embedding_litellm_model or not settings.embedding_api_key:
        raise RuntimeError("Dense retrieval credentials are not configured")
    if getattr(settings, "free_only_mode", True) and not getattr(settings, "embedding_free_tier", False):
        raise RuntimeError("Free-only mode requires an explicitly confirmed free embedding provider")
    async with asyncio.timeout(30):
        response = await aembedding(
            model=settings.embedding_litellm_model,
            input=list(texts),
            api_key=settings.embedding_api_key,
            api_base=settings.embedding_api_base or None,
            timeout=30,
            num_retries=0,
        )
    data = response.data if hasattr(response, "data") else response["data"]
    ordered = sorted(data, key=lambda item: item["index"] if isinstance(item, dict) else item.index)
    vectors = [item["embedding"] if isinstance(item, dict) else item.embedding for item in ordered]
    if len(vectors) != len(texts) or not vectors or any(not vector for vector in vectors):
        raise ValueError("Embedding response did not match the requested inputs")
    dimension = len(vectors[0])
    if any(len(vector) != dimension or any(not math.isfinite(value) for value in vector) for vector in vectors):
        raise ValueError("Embedding response contains inconsistent or invalid vectors")
    return vectors


async def ensure_embeddings(session: AsyncSession, batch_size: int = 16) -> int:
    rows = (await session.execute(select(Chunk.id, Chunk.embedding_text).where(Chunk.embedding.is_(None)).order_by(Chunk.section_order, Chunk.chunk_index))).all()
    total = 0
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        vectors = await embed_texts([row.embedding_text for row in batch])
        for row, vector in zip(batch, vectors, strict=True):
            await session.execute(update(Chunk).where(Chunk.id == row.id).values(embedding=vector))
            total += 1
        await session.commit()
    return total
