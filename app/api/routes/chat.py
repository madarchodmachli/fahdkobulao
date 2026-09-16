from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.domain.schemas import ChatMessageCreate, ChatMessageResult, ChatThreadCreate, ChatThreadResult
from app.services.book_chat import create_thread, list_threads, load_thread, send_message

router = APIRouter(prefix="/chat", tags=["book chat"])


@router.post("/threads", response_model=ChatThreadResult)
async def create(request: ChatThreadCreate, session: AsyncSession = Depends(get_session)) -> ChatThreadResult:
    return await create_thread(session, request)


@router.get("/threads", response_model=list[ChatThreadResult])
async def threads(session: AsyncSession = Depends(get_session)) -> list[ChatThreadResult]:
    return await list_threads(session)


@router.get("/threads/{thread_id}", response_model=ChatThreadResult)
async def thread(thread_id: UUID, session: AsyncSession = Depends(get_session)) -> ChatThreadResult:
    return await load_thread(session, thread_id)


@router.post("/threads/{thread_id}/messages", response_model=ChatMessageResult)
async def message(thread_id: UUID, request: ChatMessageCreate, session: AsyncSession = Depends(get_session)) -> ChatMessageResult:
    return await send_message(session, thread_id, request)
