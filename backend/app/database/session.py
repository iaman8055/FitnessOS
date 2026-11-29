"""Async engine/session management.

Phase 1 provides the engine, a request-scoped session dependency and a tenant-bound session
context manager. Phase 2 wires the tenant id from the authenticated request context.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.database.rls import set_tenant


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            echo=settings.db_echo,
        )
        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False)

    async def ping(self) -> None:
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.sessionmaker() as session:
            yield session

    @asynccontextmanager
    async def tenant_transaction(self, gym_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
        """One unit of work bound to a gym; RLS policies see ``app.gym_id`` for its duration."""
        async with self.sessionmaker() as session, session.begin():
            await set_tenant(session, gym_id)
            yield session

    async def dispose(self) -> None:
        await self.engine.dispose()
