#!/usr/bin/env python3
from __future__ import annotations

import asyncio

from app.core.database import SessionFactory
from app.services.localization import seed_profiles
from app.services.model_registry import seed_models
from app.services.usage import seed_app_settings


async def seed() -> None:
    async with SessionFactory() as session:
        await seed_profiles(session)
        await seed_models(session)
        await seed_app_settings(session)


if __name__ == "__main__":
    asyncio.run(seed())

