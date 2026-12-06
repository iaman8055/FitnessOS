"""Invitation endpoints. Invitee-side endpoints take the token in the JSON body (not the URL) so
it never lands in access logs; emailed links carry it in the URL fragment for the same reason."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.core.resources import Resources, get_resources
from app.integrations.email.base import send_safely
from app.modules.auth.router import _client, _token_response
from app.modules.auth.schemas import TokenResponse
from app.modules.invitations.models import Invitation
from app.modules.invitations.permissions import STAFF_INVITE
from app.modules.invitations.service import InvitationService
from app.schemas import Page, StrictModel
from app.security.context import RequestContext, public, require_permission

gym_router = APIRouter(tags=["invitations"])
auth_router = APIRouter(tags=["auth"])

Res = Annotated[Resources, Depends(get_resources)]
CanInvite = Annotated[RequestContext, Depends(require_permission(STAFF_INVITE))]


class InvitationCreate(StrictModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    kind: Literal["owner", "staff", "trainer", "member"]
    role_id: uuid.UUID | None = Field(
        default=None, description="Staff only; defaults to Front desk"
    )


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    kind: str
    role_id: uuid.UUID
    status: Literal["pending", "accepted", "revoked", "expired"]
    expires_at: datetime
    created_at: datetime
    accepted_at: datetime | None

    @classmethod
    def of(cls, inv: Invitation, now: datetime | None = None) -> "InvitationOut":
        from app.core.clock import utcnow

        state = inv.status
        if state == "pending" and inv.expires_at <= (now or utcnow()):
            state = "expired"
        return cls(
            id=inv.id,
            email=inv.email,
            full_name=inv.full_name,
            kind=inv.kind,
            role_id=inv.role_id,
            status=state,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
            accepted_at=inv.accepted_at,
        )


class TokenBody(StrictModel):
    token: str = Field(min_length=40, max_length=200)


class AcceptBody(TokenBody):
    password: str = Field(min_length=1, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)


class InvitationPreviewOut(BaseModel):
    gym_name: str
    email: str
    full_name: str
    kind: str
    expires_at: datetime
    account_exists: bool


@gym_router.post("", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    body: InvitationCreate, ctx: CanInvite, background: BackgroundTasks, res: Res
) -> InvitationOut:
    inv, email = await InvitationService(res).create(
        ctx,
        email=body.email.lower(),
        full_name=body.full_name,
        kind=body.kind,
        role_id=body.role_id,
    )
    background.add_task(send_safely, res.email, email)
    return InvitationOut.of(inv)


@gym_router.get("", response_model=Page[InvitationOut])
async def list_invitations(
    ctx: CanInvite,
    res: Res,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    status_filter: Annotated[
        Literal["pending", "accepted", "revoked"] | None, Query(alias="status")
    ] = None,
) -> Page[InvitationOut]:
    rows, total = await InvitationService(res).list(
        ctx, page=page, page_size=page_size, status=status_filter
    )
    return Page(
        items=[InvitationOut.of(r) for r in rows], page=page, page_size=page_size, total=total
    )


@gym_router.post("/{invitation_id}/revoke", response_model=InvitationOut)
async def revoke_invitation(invitation_id: uuid.UUID, ctx: CanInvite, res: Res) -> InvitationOut:
    return InvitationOut.of(await InvitationService(res).revoke(ctx, invitation_id))


@auth_router.post(
    "/invitations/preview", response_model=InvitationPreviewOut, dependencies=[Depends(public)]
)
async def preview_invitation(body: TokenBody, request: Request, res: Res) -> InvitationPreviewOut:
    p = await InvitationService(res).preview(body.token, _client(request))
    return InvitationPreviewOut(
        gym_name=p.gym_name,
        email=p.email,
        full_name=p.full_name,
        kind=p.kind,
        expires_at=p.expires_at,
        account_exists=p.account_exists,
    )


@auth_router.post(
    "/invitations/accept", response_model=TokenResponse, dependencies=[Depends(public)]
)
async def accept_invitation(
    body: AcceptBody, request: Request, response: Response, res: Res
) -> TokenResponse:
    bundle = await InvitationService(res).accept(
        body.token, password=body.password, full_name=body.full_name, client=_client(request)
    )
    return _token_response(response, res, bundle)
