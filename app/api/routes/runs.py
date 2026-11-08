from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from sqlalchemy import select

from app.db.models import AIRun
from app.domain.schemas import AIRunAuditResult
from app.services.ai_gateway import parse_task_envelope, runAI
from app.services.generation import load_run_result
from fastapi.responses import Response, ORJSONResponse

router = APIRouter(prefix="/runs", tags=["runs"])


@router.get("/{run_id}/export")
async def export_run(run_id: UUID, format: Literal["markdown", "json", "text"] = "markdown", session: AsyncSession = Depends(get_session)):
    try:
        result = await load_run_result(session, run_id)
    except ValueError:
        raise HTTPException(404, "Run not found") from None
    if result.status != "completed" or not result.exportable:
        raise HTTPException(409, "Only validated completed adaptations may be exported")
    extension = {"markdown": "md", "json": "json", "text": "txt"}[format]
    headers = {"Content-Disposition": f'attachment; filename="adaptation-{run_id}.{extension}"'}
    if format == "json":
        return ORJSONResponse(result.model_dump(mode="json"), headers=headers)
    output = result.output_markdown or ""
    if format == "text":
        output = (result.title or "") + "\n\n" + "\n\n".join(item.paragraph_text for item in result.provenance)
    return Response(output, media_type="text/markdown" if format == "markdown" else "text/plain", headers=headers)


@router.get("", response_model=list[AIRunAuditResult])
async def runs(
    status: str | None = None,
    mode: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[AIRunAuditResult]:
    query = select(AIRun).order_by(AIRun.created_at.desc(), AIRun.id.desc()).limit(limit).offset(offset)
    if status:
        query = query.where(AIRun.status == status)
    if mode:
        query = query.where(AIRun.mode == mode)
    rows = (await session.execute(query)).scalars().all()
    return [AIRunAuditResult.model_validate(row) for row in rows]


@router.post("/{run_id}/rerun", response_model=AIRunAuditResult)
async def rerun(run_id: UUID, session: AsyncSession = Depends(get_session)) -> AIRunAuditResult:
    source = await session.get(AIRun, run_id)
    if source is None:
        raise HTTPException(404, "AI run not found")
    execution = await runAI(session, parse_task_envelope(source.input_text), replay=source)
    row = await session.get(AIRun, execution.run_id)
    if row is None:
        raise HTTPException(500, "Re-run audit record was not saved")
    return AIRunAuditResult.model_validate(row)


@router.get("/{run_id}", response_model=AIRunAuditResult)
async def run_detail(run_id: UUID, session: AsyncSession = Depends(get_session)) -> AIRunAuditResult:
    row = await session.get(AIRun, run_id)
    if row is None:
        raise HTTPException(404, "AI run not found")
    return AIRunAuditResult.model_validate(row)
