from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.domain.schemas import (
    PromptAddendumResult,
    PromptAddendumVersionResult,
    PromptBaseResult,
    PromptDraftRequest,
    PromptPublishRequest,
    PromptRollbackRequest,
    SystemPromptResult,
)
from app.services.system_prompt import (
    buildSystemPrompt,
    prompt_addendum,
    prompt_base,
    publish_addendum,
    rollback_addendum,
    save_addendum_draft,
)

router = APIRouter(prefix="/prompt", tags=["prompt governance"])


@router.get("/base", response_model=PromptBaseResult)
async def base(session: AsyncSession = Depends(get_session)) -> PromptBaseResult:
    return await prompt_base(session)


@router.get("/addendum", response_model=PromptAddendumResult)
async def addendum(session: AsyncSession = Depends(get_session)) -> PromptAddendumResult:
    return await prompt_addendum(session)


@router.post("/addendum/draft", response_model=PromptAddendumVersionResult)
async def draft(
    request: PromptDraftRequest,
    session: AsyncSession = Depends(get_session),
) -> PromptAddendumVersionResult:
    return await save_addendum_draft(session, request.content, request.note)


@router.post("/addendum/publish", response_model=PromptAddendumVersionResult)
async def publish(
    request: PromptPublishRequest,
    session: AsyncSession = Depends(get_session),
) -> PromptAddendumVersionResult:
    return await publish_addendum(
        session,
        content=request.content,
        note=request.note,
        expected_active_version=request.expectedActiveVersion,
    )


@router.post("/addendum/rollback", response_model=PromptAddendumVersionResult)
async def rollback(
    request: PromptRollbackRequest,
    session: AsyncSession = Depends(get_session),
) -> PromptAddendumVersionResult:
    return await rollback_addendum(session, request.toVersion)


@router.get("/effective", response_model=SystemPromptResult)
async def effective(session: AsyncSession = Depends(get_session)) -> SystemPromptResult:
    return await buildSystemPrompt(session)
