from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.repositories import list_runs
from app.domain.schemas import RunResult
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


@router.get("")
async def runs(
    status: str | None = None,
    model_config_id: UUID | None = None,
    profile_id: str | None = None,
    comparison_group_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    rows = await list_runs(
        session,
        status=status,
        model_config_id=model_config_id,
        profile_id=profile_id,
        comparison_group_id=comparison_group_id,
        limit=limit,
        offset=offset,
    )
    return [
        {
            "run_id": str(row.id), "comparison_group_id": str(row.comparison_group_id) if row.comparison_group_id else None,
            "status": row.status, "model_config_id": str(row.model_config_id) if row.model_config_id else None,
            "profile_id": row.profile_id, "target_mode": row.target_mode, "target_section_id": row.target_section_id,
            "started_at": row.started_at, "completed_at": row.completed_at, "latency_ms": row.latency_ms,
            "total_tokens": row.total_tokens, "estimated_cost_usd": row.estimated_cost_usd,
        }
        for row in rows
    ]


@router.get("/{run_id}", response_model=RunResult)
async def run_detail(run_id: UUID, session: AsyncSession = Depends(get_session)) -> RunResult:
    try:
        return await load_run_result(session, run_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
