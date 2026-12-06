"""Append-only audit trail. Callers pass the session of the transaction they're in, so the audit
row commits (or rolls back) with the change it describes."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import REDACT_KEYS, REDACTED
from app.core.request_context import get_request_id, get_support_session
from app.modules.audit.models import AuditLog


def _redact(changes: dict[str, Any] | None) -> dict[str, Any] | None:
    if changes is None:
        return None
    return {k: (REDACTED if REDACT_KEYS.search(k) else v) for k, v in changes.items()}


async def record(
    session: AsyncSession,
    action: str,
    *,
    gym_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    changes: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    session.add(
        AuditLog(
            gym_id=gym_id,
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            changes=_redact(changes),
            ip=ip,
            request_id=get_request_id(),
            support_session_id=get_support_session(),
        )
    )
    await session.flush()


async def list_for_gym(
    session: AsyncSession, gym_id: uuid.UUID, *, page: int, page_size: int
) -> tuple[list[AuditLog], int]:
    base = select(AuditLog).where(AuditLog.gym_id == gym_id)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = await session.scalars(
        base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return list(rows), int(total or 0)
