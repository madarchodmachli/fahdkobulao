from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatMessage, ChatThread, Chunk, LocalizationProfile
from app.domain.schemas import AIRunRequest, ChatMessageCreate, ChatMessageResult, ChatThreadCreate, ChatThreadResult, UsageMetrics
from app.services.ai_gateway import runAI
from app.services.llm_gateway import safe_provider_message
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
        created_at=row.created_at,
        usage=UsageMetrics(input_tokens=row.input_tokens, output_tokens=row.output_tokens,
                           total_tokens=row.total_tokens, estimated_cost_usd=row.estimated_cost_usd),
        ai_run_id=getattr(row, "ai_run_id", None),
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
        scope_filter = Chunk.section_id == thread.section_id if thread.scope == "section" else true()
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
    model = await _ready_model(session, request.model_config_id)
    profile = await session.get(LocalizationProfile, request.profile_id)
    if profile is None or not profile.enabled:
        raise HTTPException(422, "Select an enabled localization profile")
    if request.section_id and not await session.scalar(select(Chunk.id).where(Chunk.section_id == request.section_id).limit(1)):
        raise HTTPException(422, "Select an existing source section")
    row = ChatThread(**request.model_dump(exclude={"model_config_id"}), model_config_id=model.id)
    session.add(row)
    await session.commit()
    return await load_thread(session, row.id)


async def _passages(session: AsyncSession, thread: ChatThread, question: str) -> list[Chunk]:
    del question
    if thread.scope == "section":
        return list((await session.execute(select(Chunk).where(
            Chunk.section_id == thread.section_id,
        ).order_by(Chunk.chunk_index))).scalars().all())
    rows = list((await session.execute(select(Chunk).order_by(
        Chunk.section_order, Chunk.chunk_index,
    ))).scalars().all())
    if not rows:
        raise HTTPException(409, "The book library is empty")
    estimated_tokens = sum(
        row.token_count_estimate or max(1, (len(row.text) + 3) // 4)
        for row in rows
    )
    if estimated_tokens > FULL_BOOK_CONTEXT_TOKEN_LIMIT:
        raise HTTPException(413, "The complete corpus exceeds the whole-book context safety limit")
    return rows


async def send_message(session: AsyncSession, thread_id: UUID, request: ChatMessageCreate) -> ChatMessageResult:
    thread = await session.get(ChatThread, thread_id)
    if thread is None:
        raise HTTPException(404, "Chat thread not found")
    await _ready_model(session, thread.model_config_id)
    await enforce_generation_quota(session)
    user = ChatMessage(thread_id=thread.id, role="user", content=request.content.strip(), status="completed", source_chunk_ids=[])
    session.add(user)
    await session.flush()
    assistant = ChatMessage(thread_id=thread.id, role="assistant", content="", status="pending", source_chunk_ids=[])
    session.add(assistant)
    thread.updated_at = datetime.now(UTC)
    await session.commit()  # Both sides of the exchange exist before the provider call.
    assistant_id = assistant.id

    sources = await _passages(session, thread, request.content)
    rendered = "\n\n".join(row.text for row in sources)
    source_sections = {row.section_id for row in sources}
    try:
        execution = await runAI(session, AIRunRequest(
            mode="discuss",
            source_text=rendered,
            request=request.content.strip(),
        ), model_config_id=thread.model_config_id)
        assistant.ai_run_id = execution.run_id
        assistant.content = execution.text.strip()
        assistant.status = execution.status
        assistant.source_chunk_ids = [row.id for row in sources]
        assistant.input_tokens = execution.usage.input_tokens
        assistant.output_tokens = execution.usage.output_tokens
        assistant.total_tokens = execution.usage.total_tokens
        assistant.estimated_cost_usd = execution.usage.estimated_cost_usd
        assistant.error_message = None if execution.status == "completed" else "AI run did not complete"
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
