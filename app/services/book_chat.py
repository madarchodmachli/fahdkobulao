from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatMessage, ChatThread, Chunk, LocalizationProfile
from app.domain.schemas import ChatMessageCreate, ChatMessageResult, ChatThreadCreate, ChatThreadResult, UsageMetrics
from app.services.author_persona import author_persona_manifest, compose_author_system
from app.services.llm_gateway import gateway, safe_provider_message
from app.services.prompt_builder import prompt
from app.services.translations import _ready_model, enforce_generation_quota

FULL_BOOK_CONTEXT_TOKEN_LIMIT = 900_000


def _message(
    row: ChatMessage,
    *,
    expected_chunk_count: int | None = None,
    context_section_count: int | None = None,
) -> ChatMessageResult:
    source_ids = list(row.source_chunk_ids or [])
    return ChatMessageResult(
        message_id=row.id, role=row.role, content=row.content, status=row.status,
        source_chunk_ids=source_ids,
        context_chunk_count=len(source_ids),
        expected_chunk_count=expected_chunk_count,
        context_section_count=context_section_count,
        context_complete=(
            row.role == "assistant"
            and expected_chunk_count is not None
            and len(set(source_ids)) == expected_chunk_count
        ),
        author_persona_version=(author_persona_manifest()["version"] if row.role == "assistant" else None),
        author_persona_sha256=(author_persona_manifest()["sha256"] if row.role == "assistant" else None),
        created_at=row.created_at,
        usage=UsageMetrics(input_tokens=row.input_tokens, output_tokens=row.output_tokens,
                           total_tokens=row.total_tokens, estimated_cost_usd=row.estimated_cost_usd),
    )


async def load_thread(session: AsyncSession, thread_id: UUID, include_messages: bool = True) -> ChatThreadResult:
    thread = await session.get(ChatThread, thread_id)
    if thread is None:
        raise HTTPException(404, "Chat thread not found")
    rows = []
    expected_chunks = None
    expected_sections = None
    if include_messages:
        rows = list((await session.execute(select(ChatMessage).where(
            ChatMessage.thread_id == thread_id,
        ).order_by(ChatMessage.created_at, ChatMessage.id))).scalars().all())
        scope_filter = Chunk.section_id == thread.section_id if thread.scope == "section" else True
        expected_chunks = await session.scalar(select(func.count()).select_from(Chunk).where(scope_filter)) or 0
        expected_sections = await session.scalar(
            select(func.count(func.distinct(Chunk.section_id))).where(scope_filter)
        ) or 0
    return ChatThreadResult(
        thread_id=thread.id, title=thread.title, scope=thread.scope, section_id=thread.section_id,
        model_config_id=thread.model_config_id, profile_id=thread.profile_id,
        created_at=thread.created_at, updated_at=thread.updated_at,
        messages=[
            _message(row, expected_chunk_count=expected_chunks, context_section_count=expected_sections)
            for row in rows
        ],
    )


async def list_threads(session: AsyncSession) -> list[ChatThreadResult]:
    ids = (await session.execute(select(ChatThread.id).order_by(ChatThread.updated_at.desc()).limit(50))).scalars().all()
    return [await load_thread(session, item, include_messages=False) for item in ids]


async def create_thread(session: AsyncSession, request: ChatThreadCreate) -> ChatThreadResult:
    await _ready_model(session, request.model_config_id)
    profile = await session.get(LocalizationProfile, request.profile_id)
    if profile is None or not profile.enabled:
        raise HTTPException(422, "Select an enabled localization profile")
    if request.section_id and not await session.scalar(select(Chunk.id).where(Chunk.section_id == request.section_id).limit(1)):
        raise HTTPException(422, "Select an existing source section")
    row = ChatThread(**request.model_dump())
    session.add(row)
    await session.commit()
    return await load_thread(session, row.id)


async def _passages(session: AsyncSession, thread: ChatThread, question: str) -> list[Chunk]:
    del question  # The full requested scope is loaded; the model receives no retrieval-limited view.
    if thread.scope == "section":
        return list((await session.execute(select(Chunk).where(
            Chunk.section_id == thread.section_id,
        ).order_by(Chunk.chunk_index))).scalars().all())
    rows = list((await session.execute(select(Chunk).order_by(
        Chunk.section_order, Chunk.chunk_index,
    ))).scalars().all())
    if not rows:
        raise HTTPException(409, "The book knowledge base is empty")
    estimated_tokens = sum(
        row.token_count_estimate or max(1, (len(row.text) + 3) // 4)
        for row in rows
    )
    if estimated_tokens > FULL_BOOK_CONTEXT_TOKEN_LIMIT:
        raise HTTPException(413, "The complete corpus exceeds the full-book context safety limit")
    return rows


async def send_message(session: AsyncSession, thread_id: UUID, request: ChatMessageCreate) -> ChatMessageResult:
    thread = await session.get(ChatThread, thread_id)
    if thread is None:
        raise HTTPException(404, "Chat thread not found")
    model = await _ready_model(session, thread.model_config_id)
    await enforce_generation_quota(session)
    profile = await session.get(LocalizationProfile, thread.profile_id)
    user = ChatMessage(thread_id=thread.id, role="user", content=request.content.strip(), status="completed", source_chunk_ids=[])
    session.add(user)
    await session.flush()
    assistant = ChatMessage(thread_id=thread.id, role="assistant", content="", status="pending", source_chunk_ids=[])
    session.add(assistant)
    thread.updated_at = datetime.now(UTC)
    await session.commit()  # Both sides of the exchange exist before the provider call.
    assistant_id = assistant.id

    sources = await _passages(session, thread, request.content)
    sections = (await session.execute(select(
        Chunk.section_order, Chunk.display_title,
    ).distinct().order_by(Chunk.section_order))).all()
    structure = "\n".join(f"{order:02d}. {title}" for order, title in sections)
    rendered = "\n\n".join(
        f"[CHUNK ID: {row.id}]\n[SECTION: {row.display_title or row.section_title}]\n<TEXT>\n{row.text}\n</TEXT>"
        for row in sources
    )
    source_sections = {row.section_id for row in sources}
    coverage_statement = (
        f"COMPLETE CORPUS LOADED: all {len(sources)} passages across "
        f"{len(source_sections)} sections are present below in canonical reading order."
        if thread.scope == "whole_book"
        else f"COMPLETE SECTION LOADED: all {len(sources)} passages in the selected section are present below."
    )
    history = list((await session.execute(select(ChatMessage).where(
        ChatMessage.thread_id == thread.id, ChatMessage.id != assistant.id,
    ).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(10))).scalars().all())
    history.reverse()
    module_system = prompt("chat_system.txt").format(
        scope_description=(f"chapter/section: {sources[0].display_title or sources[0].section_title}" if thread.scope == "section" and sources else "the complete book"),
        profile_name=profile.name, profile_rules_json=json.dumps(profile.rules, ensure_ascii=False, sort_keys=True),
        book_structure=structure, source_passages=rendered, coverage_statement=coverage_statement,
    )
    system = compose_author_system(module_system)
    messages = [{"role": "system", "content": system}]
    messages.extend({"role": row.role, "content": row.content} for row in history if row.content)
    try:
        result = await gateway.generate(model, messages)
        assistant.content = result.text.strip()
        assistant.status = "completed"
        assistant.source_chunk_ids = [row.id for row in sources]
        assistant.input_tokens = result.input_tokens
        assistant.output_tokens = result.output_tokens
        assistant.total_tokens = result.total_tokens
        assistant.estimated_cost_usd = result.estimated_cost_usd
        await session.commit()
    except Exception as exc:
        await session.rollback()
        assistant = await session.get(ChatMessage, assistant_id)
        assistant.status = "failed"
        assistant.content = "The response could not be generated."
        assistant.error_message = safe_provider_message(exc)
        await session.commit()
        raise
    return _message(
        assistant,
        expected_chunk_count=len(sources),
        context_section_count=len(source_sections),
    )
