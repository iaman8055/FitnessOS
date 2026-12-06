"""Enquiry CRM API (Phase 14): ``/gym/leads``. Available on every plan; WhatsApp messaging on a
lead additionally needs the ``whatsapp`` plan feature and the ``whatsapp.send`` permission."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.core.resources import Resources, get_resources
from app.modules.leads.permissions import LEADS_CONVERT, LEADS_MANAGE, LEADS_READ
from app.modules.leads.schemas import (
    AssigneeOut,
    ConvertBody,
    ConvertOut,
    FollowupComplete,
    FollowupCreate,
    FollowupOut,
    LeadCreate,
    LeadDetailOut,
    LeadNoteCreate,
    LeadOut,
    LeadSource,
    LeadStatus,
    LeadUpdate,
    PipelineOut,
)
from app.modules.leads.service import LeadService
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.modules.whatsapp.permissions import WHATSAPP_SEND
from app.modules.whatsapp.schemas import LeadConversationOut, MessageOut, SendBody
from app.modules.whatsapp.service import WhatsAppService
from app.schemas import Page
from app.security.context import RequestContext, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(LEADS_READ))]
Manager = Annotated[RequestContext, Depends(require_permission(LEADS_MANAGE))]
Converter = Annotated[RequestContext, Depends(require_permission(LEADS_CONVERT))]
Messenger = Annotated[RequestContext, Depends(require_permission(WHATSAPP_SEND))]
_whatsapp = [Depends(require_feature(F.WHATSAPP))]

router = APIRouter(tags=["leads"])


@router.get("", response_model=Page[LeadOut])
async def list_leads(
    ctx: Reader,
    res: Res,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    status: Annotated[list[LeadStatus] | None, Query()] = None,
    source: LeadSource | None = None,
    assigned_to: uuid.UUID | None = None,
    mine: bool = False,
    due: Literal["overdue", "today", "none"] | None = None,
    branch_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[LeadOut]:
    items, total = await LeadService(res).list_leads(
        ctx,
        q=q,
        statuses=list(status) if status else None,
        source=source,
        assigned_to=assigned_to,
        mine=mine,
        due=due,
        branch_id=branch_id,
        page=page,
        page_size=page_size,
    )
    return Page(items=items, page=page, page_size=page_size, total=total)


@router.post("", response_model=LeadDetailOut, status_code=201)
async def create_lead(body: LeadCreate, ctx: Manager, res: Res) -> LeadDetailOut:
    return await LeadService(res).create(ctx, body)


@router.get("/pipeline", response_model=PipelineOut)
async def pipeline(
    ctx: Reader, res: Res, mine: bool = False, branch_id: uuid.UUID | None = None
) -> PipelineOut:
    return await LeadService(res).pipeline(ctx, mine=mine, branch_id=branch_id)


@router.get("/followups", response_model=list[FollowupOut])
async def due_followups(
    ctx: Reader,
    res: Res,
    window: Literal["due", "week"] = "due",
    mine: bool = False,
) -> list[FollowupOut]:
    return await LeadService(res).followups(ctx, window=window, mine=mine)


@router.get("/assignees", response_model=list[AssigneeOut])
async def assignees(ctx: Reader, res: Res) -> list[AssigneeOut]:
    return await LeadService(res).assignees(ctx)


@router.get("/{lead_id}", response_model=LeadDetailOut)
async def get_lead(lead_id: uuid.UUID, ctx: Reader, res: Res) -> LeadDetailOut:
    return await LeadService(res).detail(ctx, lead_id)


@router.patch("/{lead_id}", response_model=LeadDetailOut)
async def update_lead(
    lead_id: uuid.UUID, body: LeadUpdate, ctx: Manager, res: Res
) -> LeadDetailOut:
    return await LeadService(res).update(ctx, lead_id, body)


@router.post("/{lead_id}/notes", response_model=LeadDetailOut, status_code=201)
async def add_note(
    lead_id: uuid.UUID, body: LeadNoteCreate, ctx: Manager, res: Res
) -> LeadDetailOut:
    return await LeadService(res).add_note(ctx, lead_id, body.body)


@router.post("/{lead_id}/followups", response_model=LeadDetailOut, status_code=201)
async def add_followup(
    lead_id: uuid.UUID, body: FollowupCreate, ctx: Manager, res: Res
) -> LeadDetailOut:
    return await LeadService(res).add_followup(ctx, lead_id, body)


@router.post("/{lead_id}/followups/{followup_id}/complete", response_model=LeadDetailOut)
async def complete_followup(
    lead_id: uuid.UUID,
    followup_id: uuid.UUID,
    body: FollowupComplete,
    ctx: Manager,
    res: Res,
) -> LeadDetailOut:
    return await LeadService(res).complete_followup(ctx, lead_id, followup_id, body)


@router.post("/{lead_id}/followups/{followup_id}/cancel", response_model=LeadDetailOut)
async def cancel_followup(
    lead_id: uuid.UUID, followup_id: uuid.UUID, ctx: Manager, res: Res
) -> LeadDetailOut:
    return await LeadService(res).cancel_followup(ctx, lead_id, followup_id)


@router.post("/{lead_id}/convert", response_model=ConvertOut)
async def convert_lead(
    lead_id: uuid.UUID, body: ConvertBody, ctx: Converter, res: Res
) -> ConvertOut:
    """Creates (or links) the member, sells the membership, records the payment and assigns a
    trainer in ONE transaction. Repeating the call returns the first result."""
    return await LeadService(res).convert(ctx, lead_id, body)


@router.get("/{lead_id}/conversation", response_model=LeadConversationOut, dependencies=_whatsapp)
async def lead_conversation(lead_id: uuid.UUID, ctx: Messenger, res: Res) -> LeadConversationOut:
    return await WhatsAppService(res).lead_conversation(ctx, lead_id)


@router.post(
    "/{lead_id}/messages", response_model=MessageOut, status_code=201, dependencies=_whatsapp
)
async def message_lead(lead_id: uuid.UUID, body: SendBody, ctx: Messenger, res: Res) -> MessageOut:
    return await WhatsAppService(res).send_to_lead(ctx, lead_id, body)
