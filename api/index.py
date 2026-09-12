"""Vercel ASGI entrypoint; the same application also runs locally with Uvicorn."""

from app.api.main import app

__all__ = ["app"]
