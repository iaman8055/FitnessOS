"""Trainer approval of AI-assisted plans (ARCHITECTURE §11): publishing a plan whose content was
drafted with AI needs an explicit "I have reviewed this" confirmation, which is audited."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailedError
from app.modules.audit import service as audit
from app.security.context import RequestContext


async def approve_if_ai(
    s: AsyncSession, ctx: RequestContext, plan: Any, reviewed: bool, entity_type: str
) -> None:
    if plan.origin != "ai_assisted":
        return
    if not reviewed:
        raise ValidationFailedError(
            "This plan was drafted with AI assistance. "
            "Confirm you've reviewed it before publishing.",
            field="ai_reviewed",
        )
    await audit.record(
        s,
        "ai_plan.approved",
        gym_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        entity_type=entity_type,
        entity_id=plan.id,
        changes={"member_id": str(plan.member_id) if plan.member_id else None},
        ip=ctx.ip,
    )
