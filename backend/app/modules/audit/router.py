import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.core.resources import Resources, get_resources
from app.modules.audit import service
from app.modules.audit.permissions import AUDIT_READ
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.schemas import Page
from app.security.context import RequestContext, require_permission

router = APIRouter(tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    action: str
    actor_user_id: uuid.UUID | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    changes: dict[str, Any] | None
    ip: str | None
    request_id: str | None
    created_at: datetime


@router.get(
    "/audit-logs",
    response_model=Page[AuditLogOut],
    dependencies=[Depends(require_feature(F.AUDIT_LOG))],
)
async def list_audit_logs(
    ctx: Annotated[RequestContext, Depends(require_permission(AUDIT_READ))],
    res: Annotated[Resources, Depends(get_resources)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[AuditLogOut]:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        rows, total = await service.list_for_gym(s, ctx.tenant_id, page=page, page_size=page_size)
        items = [
            AuditLogOut(
                id=r.id,
                action=r.action,
                actor_user_id=r.actor_user_id,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                changes=r.changes,
                ip=r.ip,
                request_id=r.request_id,
                created_at=r.created_at,
            )
            for r in rows
        ]
    return Page(items=items, page=page, page_size=page_size, total=total)
