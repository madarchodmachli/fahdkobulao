from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.engine import make_url
import ssl

from app.core.config import get_settings

settings = get_settings()


def database_engine_options(config):
    connect_args = {"timeout": 15, "command_timeout": 30}
    if config.db_ssl or config.cloud_mode:
        context = ssl.create_default_context(cafile=config.db_ssl_root_cert or None)
        if config.db_ssl_mode == "require":
            # Equivalent to libpq sslmode=require: encrypt the connection without
            # validating a provider-managed pooler's certificate chain.
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        elif config.db_ssl_root_cert:
            # Supabase's published 2021 CA predates OpenSSL's strict key-usage
            # requirement. Keep chain and hostname verification, but allow that
            # legacy CA profile on Python versions that enable strict mode.
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        connect_args["ssl"] = context
    if config.db_pool_mode == "transaction":
        connect_args.update(statement_cache_size=0, prepared_statement_cache_size=0)
    return {"poolclass": NullPool, "pool_pre_ping": True, "connect_args": connect_args}


database_url = make_url(settings.database_url)
if database_url.drivername in {"postgres", "postgresql"}:
    database_url = database_url.set(drivername="postgresql+asyncpg")
# Asyncpg accepts an SSL context, not libpq's sslmode query argument.
database_url = database_url.difference_update_query(["sslmode", "ssl"])
engine = create_async_engine(database_url, **database_engine_options(settings))
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session
