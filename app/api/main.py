from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import ORJSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.exc import SQLAlchemyError
from pathlib import Path
from sqlalchemy import func, select, text

from app.api.routes import auth, chat, compare, corpus, generate, models, profiles, prompts, runs, sections, settings, translations, usage
from app.core.security import COOKIE_NAME, auth_configured, same_origin, valid_session, valid_workflow_token
from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging
from app.db.models import Chunk, ModelConfig
from app.services.ingestion import ingest_if_empty
from app.services.localization import seed_profiles
from app.services.model_registry import seed_models
from app.services.usage import seed_app_settings
from app.services.system_prompt import buildSystemPrompt, seed_prompt_governance


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config = get_settings()
    configure_logging(config.debug)
    async with SessionFactory() as session:
        await seed_prompt_governance(session)
        await seed_models(session)
    if config.should_initialize:
        async with SessionFactory() as session:
            await seed_profiles(session)
            await seed_app_settings(session)
            await ingest_if_empty(session)
    yield


app = FastAPI(title="Roman Urdu Book Localization RAG", version="0.1.0", default_response_class=ORJSONResponse, lifespan=lifespan)

for router in (corpus.router, sections.router, profiles.router, models.router, generate.router, compare.router, runs.router, translations.router, chat.router, usage.router, settings.router, prompts.router):
    app.include_router(router)
app.include_router(auth.router)


@app.middleware("http")
async def owner_access(request: Request, call_next):
    config = get_settings()
    path = request.url.path
    public = path in {"/", "/health", "/auth/status", "/auth/login", "/auth/logout"} or path.startswith("/assets/")
    error = None
    if config.auth_required and not public:
        if not auth_configured(config):
            error = (503, "Owner access must be configured before using the API")
        elif valid_workflow_token(request, config):
            allowed_read = path.startswith(("/runs", "/sections", "/profiles", "/usage", "/corpus/summary", "/translations", "/chat", "/prompt"))
            allowed_write = config.workflow_writes_enabled and (
                path in {"/generate", "/compare", "/translations", "/chat/threads"}
                or (path.startswith("/adaptations/") and path.endswith("/revise"))
                or (path.startswith("/translations/") and path.endswith(("/next", "/retry", "/pause", "/resume", "/cancel")))
                or (path.startswith("/chat/threads/") and path.endswith("/messages"))
            )
            if not ((request.method in {"GET", "HEAD"} and allowed_read) or (request.method == "POST" and allowed_write)):
                error = (403, "The workflow token does not permit this operation")
        elif not valid_session(request.cookies.get(COOKIE_NAME), config):
            error = (401, "Sign in to your workspace")
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and not same_origin(request):
            error = (403, "Cross-origin changes are not allowed")
    if error:
        response = ORJSONResponse({"error": {"type": "access_error", "message": error[1]}}, status_code=error[0])
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if path == "/" or path.startswith("/assets/"):
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response


WEB_ROOT = Path(__file__).resolve().parents[1] / "web"
app.mount("/assets", StaticFiles(directory=WEB_ROOT), name="assets")


@app.get("/", include_in_schema=False)
async def website():
    return FileResponse(WEB_ROOT / "index.html")


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return ORJSONResponse(status_code=exc.status_code, headers=exc.headers,
                          content={"error": {"type": "request_error", **detail}})


@app.exception_handler(SQLAlchemyError)
async def database_error(_request: Request, _exc: SQLAlchemyError):
    return ORJSONResponse(status_code=503, content={"error": {"type": "database_unavailable", "message": "Database unavailable. Check the Supabase connection, migrations, or whether the free project is paused."}})


@app.exception_handler(ApplicationError)
async def application_error(_request: Request, exc: ApplicationError) -> ORJSONResponse:
    return ORJSONResponse(status_code=400, content={"error": {"type": exc.error_type, "message": str(exc), "run_id": None}})


@app.get("/health")
async def health() -> dict:
    try:
        async with SessionFactory() as session:
            await session.execute(text("SELECT 1"))
            chunk_count = await session.scalar(select(func.count()).select_from(Chunk)) or 0
            available_models = await session.scalar(
                select(func.count()).select_from(ModelConfig).where(ModelConfig.available.is_(True), ModelConfig.enabled.is_(True), ModelConfig.role == "generator")
            ) or 0
            prompt = await buildSystemPrompt(session)
    except Exception:
        raise HTTPException(503, "Database unavailable or not initialized") from None
    if chunk_count != 108:
        raise HTTPException(503, "Corpus is not initialized: expected 108 chunks")
    return {
        "status": "ok",
        "database": "ok",
        "corpus_loaded": chunk_count == 108,
        "chunk_count": chunk_count,
        "available_models": available_models,
        "prompt_verified": bool(prompt.assembledSha256),
        "active_addendum_version": prompt.addendumVersion,
    }
