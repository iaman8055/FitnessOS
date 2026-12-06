"""Async engine/session management and unit-of-work helpers.

Services own the transaction boundary (ARCHITECTURE §3.1) and open exactly one of:

- ``db.tenant_transaction(gym_id)``  — tenant data; RLS sees ``app.gym_id``.
- ``db.user_transaction(user_id)``   — a user's own memberships across gyms (auth flows only).
- ``db.global_transaction()``        — global tables only (users, gyms, sessions); tenant tables
  return zero rows because no gym is bound (fail-closed).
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
from app.database.rls import set_tenant, set_user


class Database:
    def __init__(self, settings: Settings, url: str | None = None) -> None:
        self.engine: AsyncEngine = create_async_engine(
            url or settings.database_url.get_secret_value(),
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
    async def global_transaction(self) -> AsyncIterator[AsyncSession]:
        async with self.sessionmaker() as session, session.begin():
            yield session

    @asynccontextmanager
    async def tenant_transaction(self, gym_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
        """One unit of work bound to a gym; RLS policies see ``app.gym_id`` for its duration."""
        async with self.sessionmaker() as session, session.begin():
            await set_tenant(session, gym_id)
            yield session

    @asynccontextmanager
    async def user_transaction(self, user_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
        """Auth-only unit of work: the user's own ``gym_users`` rows are visible, nothing else."""
        async with self.sessionmaker() as session, session.begin():
            await set_user(session, user_id)
            yield session

    async def dispose(self) -> None:
        await self.engine.dispose()


class PlatformDatabase(Database):
    """BYPASSRLS connection for cross-tenant platform code (ADR-003). Only modules under
    ``app.modules.platform_admin`` may use it (import-lint test pending, KNOWN_ISSUES KI-7)."""

    def __init__(self, settings: Settings) -> None:
        if settings.database_platform_url is None:
            self.configured = False
            super().__init__(settings)
            return
        self.configured = True
        super().__init__(settings, settings.database_platform_url.get_secret_value())
