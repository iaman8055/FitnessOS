"""WhatsApp API (Phase 14).

* ``/gym/whatsapp/*``: account connection (owner), template sync, the shared inbox.
* ``/integrations/whatsapp/webhook``: Meta's verification handshake (GET) and signed event
  delivery (POST). No user auth: the GET checks the verify token, the POST checks
  ``X-Hub-Signature-256`` against the app secret before anything is parsed.
"""

import hmac
import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse

from app.core.errors import (
    ForbiddenError,
    ServiceUnavailableError,
    UnauthenticatedError,
    ValidationFailedError,
)
from app.core.resources import Resources, get_resources
from app.integrations.whatsapp.webhook import parse_webhook, verify_signature
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.modules.whatsapp.permissions import WHATSAPP_MANAGE, WHATSAPP_SEND
from app.modules.whatsapp.schemas import (
    AccountConnect,
    AccountOut,
    ConversationDetailOut,
    ConversationOut,
    MessageOut,
    SendBody,
    SimulateInbound,
    TemplateOut,
)
from app.modules.whatsapp.service import WhatsAppService, ingest
from app.security.context import RequestContext, _mark, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Sender = Annotated[RequestContext, Depends(require_permission(WHATSAPP_SEND))]
Admin = Annotated[RequestContext, Depends(require_permission(WHATSAPP_MANAGE))]
MAX_WEBHOOK_BYTES = 1_000_000

router = APIRouter(tags=["whatsapp"], dependencies=[Depends(require_feature(F.WHATSAPP))])
webhook_router = APIRouter(tags=["integrations"])


# --- account & templates --------------------------------------------------------------------


@router.get("/account", response_model=AccountOut)
async def get_account(ctx: Sender, res: Res) -> AccountOut:
    return await WhatsAppService(res).account(ctx)


@router.put("/account", response_model=AccountOut)
async def connect_account(body: AccountConnect, ctx: Admin, res: Res) -> AccountOut:
    return await WhatsAppService(res).connect(ctx, body)


@router.delete("/account", response_model=AccountOut)
async def disconnect_account(ctx: Admin, res: Res) -> AccountOut:
    return await WhatsAppService(res).disconnect(ctx)


@router.get("/templates", response_model=list[TemplateOut])
async def list_templates(ctx: Sender, res: Res, approved_only: bool = True) -> list[TemplateOut]:
    return await WhatsAppService(res).templates(ctx, approved_only)


@router.post("/templates/sync", response_model=list[TemplateOut])
async def sync_templates(ctx: Admin, res: Res) -> list[TemplateOut]:
    return await WhatsAppService(res).sync_templates(ctx)


# --- inbox ---------------------------------------------------------------------------------


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    ctx: Sender,
    res: Res,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ConversationOut]:
    return await WhatsAppService(res).conversations(ctx, q=q, unread_only=unread_only, limit=limit)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: uuid.UUID, ctx: Sender, res: Res
) -> ConversationDetailOut:
    return await WhatsAppService(res).conversation(ctx, conversation_id)


@router.post("/conversations/{conversation_id}/read", status_code=204)
async def mark_read(conversation_id: uuid.UUID, ctx: Sender, res: Res) -> None:
    await WhatsAppService(res).mark_read(ctx, conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages", response_model=MessageOut, status_code=201
)
async def send_message(
    conversation_id: uuid.UUID, body: SendBody, ctx: Sender, res: Res
) -> MessageOut:
    return await WhatsAppService(res).send_to_conversation(ctx, conversation_id, body)


@router.post("/simulate-inbound", status_code=204, include_in_schema=True)
async def simulate_inbound(body: SimulateInbound, ctx: Admin, res: Res) -> None:
    """Development only (``WHATSAPP_PROVIDER=fake``): pretend a contact messaged the gym."""
    await WhatsAppService(res).simulate_inbound(ctx, body)


# --- Meta webhook ----------------------------------------------------------------------------


async def _verify_request(
    res: Res,
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
) -> None:
    expected = res.settings.whatsapp_verify_token
    if expected is None:
        raise ServiceUnavailableError("WhatsApp webhooks are not configured")
    if mode != "subscribe" or not hmac.compare_digest(
        (token or "").encode(), expected.get_secret_value().encode()
    ):
        raise ForbiddenError("Verification failed")


async def _signed_body(request: Request, res: Res) -> bytes:
    secret = res.settings.whatsapp_app_secret
    if secret is None:
        raise ServiceUnavailableError("WhatsApp webhooks are not configured")
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise ValidationFailedError("Payload too large")
    if not verify_signature(
        secret.get_secret_value(), body, request.headers.get("X-Hub-Signature-256")
    ):
        raise UnauthenticatedError("Invalid webhook signature", code="BAD_SIGNATURE")
    return body


verify_request = _mark(_verify_request, "integration", "whatsapp-verify")
signed_body = _mark(_signed_body, "integration", "whatsapp")  # type: ignore[arg-type]


@webhook_router.get("/webhook", response_class=PlainTextResponse)
async def verify_webhook(
    _: Annotated[None, Depends(verify_request)],
    challenge: Annotated[str, Query(alias="hub.challenge", max_length=200)] = "",
) -> PlainTextResponse:
    return PlainTextResponse(challenge)


@webhook_router.post("/webhook")
async def receive_webhook(body: Annotated[bytes, Depends(signed_body)], res: Res) -> dict[str, Any]:
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise ValidationFailedError("Body is not JSON") from exc
    if not isinstance(payload, dict):
        raise ValidationFailedError("Unexpected payload")
    stored = await ingest(res, parse_webhook(payload))
    return {"ok": True, "stored": stored}
