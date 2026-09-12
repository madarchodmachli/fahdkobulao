from __future__ import annotations

from datetime import UTC, datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.core.config import get_settings
from app.core.security import COOKIE_NAME, auth_configured, make_session, same_origin, valid_session, verify_password

router = APIRouter(prefix="/auth", tags=["owner access"])


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


@router.get("/status")
async def status(request: Request) -> dict:
    config = get_settings()
    return {"configured": auth_configured(config), "authenticated": valid_session(request.cookies.get(COOKIE_NAME), config)}


async def rate_limit_login(session: AsyncSession) -> None:
    # A transaction lock and persistent row work across Vercel instances.
    await session.execute(text("SELECT pg_advisory_xact_lock(682721)"))
    await session.execute(text("DELETE FROM login_attempts WHERE attempted_at < now() - interval '1 day'"))
    count = await session.scalar(text("SELECT count(*) FROM login_attempts WHERE attempted_at > now() - interval '5 minutes'"))
    if count >= 10:
        await session.rollback()
        raise HTTPException(429, "Too many login attempts. Try again in five minutes.", headers={"Retry-After": "300"})
    await session.execute(text("INSERT INTO login_attempts DEFAULT VALUES"))
    await session.commit()


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict:
    config = get_settings()
    if not same_origin(request):
        raise HTTPException(403, "Cross-origin login is not allowed")
    if not auth_configured(config):
        raise HTTPException(503, "Owner login has not been configured")
    await rate_limit_login(session)
    if not verify_password(payload.password, config.owner_password_hash):
        raise HTTPException(401, "Incorrect owner password")
    response.set_cookie(COOKIE_NAME, make_session(config), httponly=True, secure=config.cloud_mode,
                        samesite="strict", max_age=config.session_hours * 3600, path="/")
    return {"authenticated": True}


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict:
    if not same_origin(request):
        raise HTTPException(403, "Cross-origin logout is not allowed")
    response.delete_cookie(COOKIE_NAME, path="/", secure=get_settings().cloud_mode, httponly=True, samesite="strict")
    return {"authenticated": False}
