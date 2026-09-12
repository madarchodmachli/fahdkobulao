from __future__ import annotations

from sqlalchemy import desc, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import RetrievalError
from app.db.models import AppSetting, Chunk
from app.domain.schemas import SourcePassage
from app.services.embeddings import embed_texts

HARD_CONTEXT_CHUNKS = 8
DEFAULT_CONTEXT_TOKENS = 6000


def _token_estimate(row: Chunk) -> int:
    return max(1, getattr(row, "token_count_estimate", None) or (len(row.text) + 3) // 4)


async def _context_limits(session: AsyncSession) -> tuple[int, int]:
    cap = await session.get(AppSetting, "maximum_context_chunks")
    budget = await session.get(AppSetting, "maximum_context_tokens")
    return (
        max(1, min(HARD_CONTEXT_CHUNKS, int(cap.value) if cap else HARD_CONTEXT_CHUNKS)),
        max(1, min(DEFAULT_CONTEXT_TOKENS, int(budget.value) if budget else DEFAULT_CONTEXT_TOKENS)),
    )


def _passage(row: Chunk, *, reason: str, score: float | None, target: bool, lexical: float | None = None, dense: float | None = None) -> SourcePassage:
    return SourcePassage(
        chunk_id=row.id,
        section_id=row.section_id,
        section_order=row.section_order,
        section_title=row.display_title or row.section_title or row.section_id,
        chunk_index=row.chunk_index,
        page_start=row.page_start,
        page_end=row.page_end,
        text=row.text,
        retrieval_reason=reason,
        retrieval_score=score,
        lexical_score=lexical,
        dense_score=dense,
        is_target=target,
    )


async def retrieve_section(session: AsyncSession, section_id: str) -> list[SourcePassage]:
    target = (await session.execute(select(Chunk).where(Chunk.section_id == section_id).order_by(Chunk.chunk_index))).scalars().all()
    if not target:
        raise RetrievalError("The selected section was not found")
    maximum_chunks, maximum_tokens = await _context_limits(session)
    token_count = sum(_token_estimate(row) for row in target)
    if len(target) > maximum_chunks or token_count > maximum_tokens:
        raise RetrievalError("The whole section exceeds the configured context limit; increase the limit before adapting it")
    rows: list[tuple[Chunk, str, bool]] = [(row, "target_section", True) for row in target]
    if len(target) < maximum_chunks:
        previous = (await session.execute(
            select(Chunk).where(Chunk.section_order < target[0].section_order).order_by(desc(Chunk.section_order), desc(Chunk.chunk_index)).limit(1)
        )).scalar_one_or_none()
        following = (await session.execute(
            select(Chunk).where(Chunk.section_order > target[-1].section_order).order_by(Chunk.section_order, Chunk.chunk_index).limit(1)
        )).scalar_one_or_none()
        if previous and token_count + _token_estimate(previous) <= maximum_tokens:
            rows.insert(0, (previous, "continuity_previous", False))
            token_count += _token_estimate(previous)
        if following and len(rows) < maximum_chunks and token_count + _token_estimate(following) <= maximum_tokens:
            rows.append((following, "continuity_next", False))
    return [_passage(row, reason=reason, score=1.0 if is_target else None, target=is_target) for row, reason, is_target in rows]


async def _lexical_candidates(session: AsyncSession, query_text: str) -> list[tuple[Chunk, float]]:
    query = func.websearch_to_tsquery("english", query_text)
    rank = func.ts_rank_cd(Chunk.search_vector, query).label("rank")
    rows = (await session.execute(
        select(Chunk, rank).where(Chunk.search_vector.op("@@")(query)).order_by(desc(rank), Chunk.section_order, Chunk.chunk_index).limit(12)
    )).all()
    if not rows:
        terms = [part for part in query_text.split() if len(part) > 2][:3]
        if terms:
            rows = (await session.execute(
                select(Chunk, literal(1.0).label("rank")).where(Chunk.embedding_text.contains(terms[0], autoescape=True)).order_by(Chunk.section_order, Chunk.chunk_index).limit(12)
            )).all()
    maximum = max((float(row[1]) for row in rows), default=1.0)
    return [(row[0], float(row[1]) / maximum if maximum else 0.0) for row in rows]


async def _dense_candidates(session: AsyncSession, query_text: str) -> list[tuple[Chunk, float]]:
    available = (await session.execute(select(Chunk.id).where(Chunk.embedding.is_not(None)).limit(1))).scalar_one_or_none()
    if available is None:
        raise RetrievalError("No precomputed vectors are available")
    query_vector = (await embed_texts([query_text]))[0]
    distance = Chunk.embedding.cosine_distance(query_vector).label("distance")
    rows = (await session.execute(
        select(Chunk, distance).where(Chunk.embedding.is_not(None)).order_by(distance).limit(12)
    )).all()
    return [(row[0], max(0.0, 1.0 - float(row[1]))) for row in rows]


async def retrieve_scenario(session: AsyncSession, query_text: str) -> tuple[list[SourcePassage], str]:
    settings = get_settings()
    lexical = await _lexical_candidates(session, query_text)
    lexical_scores = {row.id: score for row, score in lexical}
    rows_by_id = {row.id: row for row, _ in lexical}
    dense_scores: dict[str, float] = {}
    retrieval_mode = "lexical"
    if settings.enable_dense_retrieval:
        try:
            # A failed pgvector query must roll back before lexical reads can continue.
            # A savepoint preserves the caller's run and previously retrieved lexical rows.
            async with session.begin_nested():
                dense = await _dense_candidates(session, query_text)
            dense_scores = {row.id: score for row, score in dense}
            rows_by_id.update({row.id: row for row, _ in dense})
            retrieval_mode = "hybrid"
        except Exception:
            retrieval_mode = "lexical_fallback"
    dense_setting = await session.get(AppSetting, "retrieval_dense_weight")
    lexical_setting = await session.get(AppSetting, "retrieval_lexical_weight")
    dense_weight = float(dense_setting.value) if dense_setting else 0.65
    lexical_weight = float(lexical_setting.value) if lexical_setting else 0.35
    maximum_chunks, maximum_tokens = await _context_limits(session)
    combined: list[tuple[str, float]] = []
    for chunk_id in rows_by_id:
        if dense_scores:
            score = dense_weight * dense_scores.get(chunk_id, 0.0) + lexical_weight * lexical_scores.get(chunk_id, 0.0)
        else:
            score = lexical_scores.get(chunk_id, 0.0)
        combined.append((chunk_id, score))
    combined.sort(key=lambda item: item[1], reverse=True)
    primary = combined[:4]
    if not primary:
        raise RetrievalError("No source passage matched the scenario")
    primary_ids = {chunk_id for chunk_id, _ in primary}
    score_by_id = dict(primary)
    selected: dict[str, tuple[Chunk, str]] = {}
    for chunk_id, _score in primary:
        row = rows_by_id[chunk_id]
        selected[row.id] = (row, "scenario_primary")
        neighbor_ids = [item for item in (row.previous_chunk_id, row.next_chunk_id) if item]
        if neighbor_ids:
            neighbors = (await session.execute(select(Chunk).where(Chunk.id.in_(neighbor_ids)))).scalars().all()
            for neighbor in neighbors:
                selected.setdefault(neighbor.id, (neighbor, "scenario_adjacency"))
    top = rows_by_id[primary[0][0]]
    if _token_estimate(top) > maximum_tokens:
        raise RetrievalError("The best matching passage exceeds the configured context token limit")
    protected = [top.id, top.previous_chunk_id, top.next_chunk_id]
    priority = [key for key in protected if key in selected]
    priority += [chunk_id for chunk_id, _ in primary if chunk_id not in priority]
    priority += [chunk_id for chunk_id in selected if chunk_id not in priority]
    chosen = []
    token_count = 0
    for chunk_id in priority:
        row, reason = selected[chunk_id]
        estimate = _token_estimate(row)
        if len(chosen) < maximum_chunks and token_count + estimate <= maximum_tokens:
            chosen.append((row, reason))
            token_count += estimate
    ordered = sorted(chosen, key=lambda item: (item[0].section_order, item[0].chunk_index))
    passages = [
        _passage(
            row,
            reason=reason,
            score=score_by_id.get(row.id),
            target=row.id in primary_ids,
            lexical=lexical_scores.get(row.id),
            dense=dense_scores.get(row.id),
        )
        for row, reason in ordered
    ]
    return passages, retrieval_mode
