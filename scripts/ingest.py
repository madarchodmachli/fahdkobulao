#!/usr/bin/env python3
from __future__ import annotations

import asyncio

from app.core.database import SessionFactory
from app.services.ingestion import ingest_chunks


async def ingest() -> None:
    async with SessionFactory() as session:
        result = await ingest_chunks(session)
        print(result)


if __name__ == "__main__":
    asyncio.run(ingest())
