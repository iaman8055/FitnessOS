"""WhatsApp Business messaging (Phase 14, ADR-038).

Rules enforced here, not in the adapter:

* Free-form text only inside the 24 h customer-service window (since their last message).
* Templates (business-initiated) only to enquiries with recorded consent, or inside the window.
* Nothing at all after the contact replies STOP (until START) or consent is withdrawn.
* Provider calls happen OUTSIDE database transactions: the message is stored as ``queued``,
  sent, then marked ``sent``/``failed``; delivery/read receipts arrive by webhook.
* Webhooks are routed by phone-number ID through ``integration_credentials`` and deduplicated by
  ``wamid`` (``ON CONFLICT DO NOTHING``), so Meta's retries are harmless.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

import structlog
from sqlalchemy import Select, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.ids import new_id
from app.core.resources import Resources
from app.core.secretbox import SecretBoxError, secret_box
from app.integrations.whatsapp.base import WhatsAppCreds, WhatsAppError, render_template
from app.integrations.whatsapp.webhook import InboundMessage, PhoneBatch, StatusUpdate
from app.modules.attendance.ingest import resolve_credential
from app.modules.attendance.models import IntegrationCredential
from app.modules.audit import service as audit
from app.modules.leads.models import OPEN_STATUSES, Lead
from app.modules.leads.service import add_activity, user_names
from app.modules.members.models import Member
from app.modules.whatsapp.models import (
    WhatsAppAccount,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppTemplate,
)
from app.modules.whatsapp.schemas import (
    AccountConnect,
    AccountOut,
    ConversationDetailOut,
    ConversationOut,
    LeadConversationOut,
    MessageOut,
    SendBody,
    SendRules,
    SimulateInbound,
    TemplateOut,
)
from app.security.context import RequestContext

logger = structlog.stdlib.get_logger(__name__)

WINDOW = timedelta(hours=24)
KIND = "whatsapp_phone"
STOP_WORDS = frozenset({"STOP", "UNSUBSCRIBE", "STOP ALL"})
START_WORDS = frozenset({"START", "SUBSCRIBE", "UNSTOP"})
_RANK = {"queued": 0, "sent": 1, "delivered": 2, "read": 3}


def lookup_key(phone_number_id: str) -> str:
    return f"wa:{phone_number_id}"


def window_closes(conv: WhatsAppConversation | None) -> datetime | None:
    if conv is None or conv.last_inbound_at is None:
        return None
    return conv.last_inbound_at + WINDOW


def send_rules(conv: WhatsAppConversation | None, lead: Lead | None, connected: bool) -> SendRules:
    now = utcnow()
    closes = window_closes(conv)
    in_window = closes is not None and closes > now
    reason: str | None = None
    if not connected:
        reason = "Connect a WhatsApp Business number in Settings first."
    elif conv is not None and conv.opted_out_at is not None:
        reason = "They replied STOP. You can message again after they send START."
    elif lead is not None and lead.whatsapp_opt_out_at is not None:
        reason = "They withdrew consent to WhatsApp messages."
    if reason:
        return SendRules(
            account_connected=connected, can_text=False, can_template=False, blocked_reason=reason
        )
    consent = lead is not None and lead.whatsapp_opt_in_at is not None
    can_template = in_window or consent
    if not in_window and not can_template:
        reason = (
            "They haven't messaged in the last 24 hours and haven't agreed to WhatsApp "
            "messages. Record their consent on the enquiry to send a template."
        )
    elif not in_window:
        reason = "More than 24 hours since their last message: only approved templates."
    return SendRules(
        account_connected=True, can_text=in_window, can_template=can_template, blocked_reason=reason
    )


def _preview(body: str) -> str:
    flat = " ".join(body.split())
    return flat if len(flat) <= 120 else flat[:117] + "..."


def _member_name(m: Member | None) -> str | None:
    return " ".join(p for p in (m.first_name, m.last_name) if p) if m else None


class WhatsAppService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- account -----------------------------------------------------------------------

    def _webhook_url(self) -> str:
        return (
            f"{self.res.settings.public_app_url.rstrip('/')}"
            f"{self.res.settings.api_prefix}/integrations/whatsapp/webhook"
        )

    def _account_out(self, acct: WhatsAppAccount | None) -> AccountOut:
        settings = self.res.settings
        live = acct is not None and acct.status != "disconnected"
        return AccountOut(
            provider=settings.whatsapp_provider,
            connected=live,
            status=acct.status if acct else None,
            waba_id=acct.waba_id if live and acct else None,
            phone_number_id=acct.phone_number_id if live and acct else None,
            display_phone=acct.display_phone if live and acct else None,
            verified_name=acct.verified_name if live and acct else None,
            token_hint=acct.token_hint if live and acct else None,
            last_error=acct.last_error if acct else None,
            templates_synced_at=acct.templates_synced_at if live and acct else None,
            webhook_url=self._webhook_url(),
            webhook_ready=settings.whatsapp_app_secret is not None
            and settings.whatsapp_verify_token is not None,
            can_simulate=settings.whatsapp_provider == "fake",
        )

    async def _account(self, s: AsyncSession, gym_id: uuid.UUID) -> WhatsAppAccount | None:
        acct: WhatsAppAccount | None = await s.scalar(
            select(WhatsAppAccount).where(WhatsAppAccount.gym_id == gym_id)
        )
        return acct

    async def account(self, ctx: RequestContext) -> AccountOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            return self._account_out(await self._account(s, ctx.tenant_id))

    async def connect(self, ctx: RequestContext, body: AccountConnect) -> AccountOut:
        gym_id = ctx.tenant_id
        key = lookup_key(body.phone_number_id)
        async with self.res.db.global_transaction() as s:
            other = await s.scalar(
                select(IntegrationCredential.gym_id).where(
                    IntegrationCredential.lookup_key == key,
                    IntegrationCredential.kind == KIND,
                    IntegrationCredential.revoked_at.is_(None),
                )
            )
        if other is not None and other != gym_id:
            raise ConflictError(
                "This WhatsApp number is connected to another gym", code="WHATSAPP_NUMBER_TAKEN"
            )
        creds = WhatsAppCreds(body.waba_id, body.phone_number_id, body.access_token)
        try:
            info = await self.res.whatsapp.phone_info(creds)
        except WhatsAppError as exc:
            raise ValidationFailedError(
                f"WhatsApp didn't accept these details: {exc}", field="access_token"
            ) from exc
        try:
            token_enc = secret_box(self.res.settings).encrypt(body.access_token)
        except SecretBoxError as exc:
            raise ConflictError(str(exc), code="ENCRYPTION_NOT_CONFIGURED") from exc

        async with self.res.db.tenant_transaction(gym_id) as s:
            acct = await self._account(s, gym_id)
            if acct is None:
                acct = WhatsAppAccount(gym_id=gym_id, waba_id=body.waba_id, phone_number_id="")
                s.add(acct)
            changed_number = acct.phone_number_id != body.phone_number_id
            acct.waba_id = body.waba_id
            acct.phone_number_id = body.phone_number_id
            acct.display_phone = info.display_phone
            acct.verified_name = info.verified_name
            acct.access_token_enc = token_enc
            acct.token_hint = body.access_token[-4:]
            acct.status, acct.last_error = "active", None
            acct.connected_by = ctx.user_id
            if changed_number:
                acct.templates_synced_at = None
            await s.flush()
            # Route webhooks for this number to this gym (global table, no RLS).
            for cred in await s.scalars(
                select(IntegrationCredential).where(
                    IntegrationCredential.gym_id == gym_id,
                    IntegrationCredential.kind == KIND,
                    IntegrationCredential.revoked_at.is_(None),
                )
            ):
                if cred.lookup_key != key:
                    cred.revoked_at = utcnow()
            exists = await s.scalar(
                select(IntegrationCredential.id).where(
                    IntegrationCredential.lookup_key == key,
                    IntegrationCredential.kind == KIND,
                    IntegrationCredential.revoked_at.is_(None),
                )
            )
            if exists is None:
                s.add(
                    IntegrationCredential(
                        gym_id=gym_id,
                        kind=KIND,
                        subject_id=acct.id,
                        lookup_key=key,
                        hint=body.phone_number_id[-6:],
                    )
                )
            await audit.record(
                s,
                "whatsapp.connected",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="whatsapp_account",
                entity_id=acct.id,
                changes={"phone_number_id": body.phone_number_id, "waba_id": body.waba_id},
                ip=ctx.ip,
            )
            await s.flush()
            await s.refresh(acct)
            return self._account_out(acct)

    async def disconnect(self, ctx: RequestContext) -> AccountOut:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            acct = await self._account(s, gym_id)
            if acct is None or acct.status == "disconnected":
                return self._account_out(acct)
            acct.status, acct.access_token_enc, acct.token_hint = "disconnected", None, None
            for cred in await s.scalars(
                select(IntegrationCredential).where(
                    IntegrationCredential.gym_id == gym_id,
                    IntegrationCredential.kind == KIND,
                    IntegrationCredential.revoked_at.is_(None),
                )
            ):
                cred.revoked_at = utcnow()
            await audit.record(
                s,
                "whatsapp.disconnected",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="whatsapp_account",
                entity_id=acct.id,
                ip=ctx.ip,
            )
            await s.flush()
            await s.refresh(acct)
            return self._account_out(acct)

    async def creds_in(
        self, s: AsyncSession, gym_id: uuid.UUID
    ) -> tuple[WhatsAppAccount, WhatsAppCreds]:
        acct = await self._account(s, gym_id)
        if acct is None or acct.status == "disconnected" or not acct.access_token_enc:
            raise ConflictError(
                "Connect a WhatsApp Business number in Settings first",
                code="WHATSAPP_NOT_CONNECTED",
            )
        try:
            token = secret_box(self.res.settings).decrypt(acct.access_token_enc)
        except SecretBoxError as exc:
            raise ConflictError(
                "The stored WhatsApp token can't be read. Reconnect the account.",
                code="WHATSAPP_TOKEN_UNREADABLE",
            ) from exc
        return acct, WhatsAppCreds(acct.waba_id, acct.phone_number_id, token)

    # --- templates -----------------------------------------------------------------------

    @staticmethod
    def _template_out(t: WhatsAppTemplate) -> TemplateOut:
        return TemplateOut(
            id=t.id,
            name=t.name,
            language=t.language,
            category=t.category,
            status=t.status,
            body=t.body,
            param_count=t.param_count,
            synced_at=t.synced_at,
        )

    async def templates(self, ctx: RequestContext, approved_only: bool) -> list[TemplateOut]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = select(WhatsAppTemplate).where(WhatsAppTemplate.gym_id == ctx.tenant_id)
            if approved_only:
                q = q.where(WhatsAppTemplate.status == "approved")
            rows = await s.scalars(q.order_by(WhatsAppTemplate.name, WhatsAppTemplate.language))
            return [self._template_out(t) for t in rows]

    async def sync_templates(self, ctx: RequestContext) -> list[TemplateOut]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            _, creds = await self.creds_in(s, gym_id)
        try:
            remote = await self.res.whatsapp.list_templates(creds)
        except WhatsAppError as exc:
            async with self.res.db.tenant_transaction(gym_id) as s:
                acct = await self._account(s, gym_id)
                if acct is not None and exc.code == 190:
                    acct.status, acct.last_error = "error", str(exc)[:300]
            raise ConflictError(str(exc), code="WHATSAPP_ERROR") from exc
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            existing = {
                (t.name, t.language): t
                for t in await s.scalars(
                    select(WhatsAppTemplate).where(WhatsAppTemplate.gym_id == gym_id)
                )
            }
            seen: set[tuple[str, str]] = set()
            for r in remote:
                k = (r.name[:512], r.language[:15])
                if k in seen:
                    continue
                seen.add(k)
                t = existing.get(k)
                if t is None:
                    t = WhatsAppTemplate(gym_id=gym_id, name=k[0], language=k[1])
                    s.add(t)
                t.category, t.status = r.category[:20], r.status[:20]
                t.body, t.param_count, t.components = r.body, r.param_count, r.components
                t.synced_at = now
            for k, t in existing.items():
                if k not in seen:
                    await s.delete(t)
            acct = await self._account(s, gym_id)
            if acct is not None:
                acct.templates_synced_at = now
                if acct.status == "error":
                    acct.status, acct.last_error = "active", None
        return await self.templates(ctx, approved_only=False)

    # --- conversations -------------------------------------------------------------------

    def _scoped_convs(self, ctx: RequestContext) -> Select[WhatsAppConversation, Lead, Member]:
        q = (
            select(WhatsAppConversation, Lead, Member)
            .outerjoin(
                Lead,
                (Lead.gym_id == WhatsAppConversation.gym_id)
                & (Lead.id == WhatsAppConversation.lead_id),
            )
            .outerjoin(
                Member,
                (Member.gym_id == WhatsAppConversation.gym_id)
                & (Member.id == WhatsAppConversation.member_id),
            )
            .where(WhatsAppConversation.gym_id == ctx.tenant_id)
        )
        if ctx.branch_scope is not None:
            q = q.where(
                or_(Lead.branch_id.is_(None), Lead.branch_id.in_(ctx.branch_scope)),
                or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope)),
            )
        return q

    @staticmethod
    def _conv_out(
        c: WhatsAppConversation, lead: Lead | None, member: Member | None
    ) -> ConversationOut:
        closes = window_closes(c)
        return ConversationOut(
            id=c.id,
            contact_phone=c.contact_phone,
            contact_name=c.contact_name,
            lead_id=lead.id if lead else None,
            lead_name=lead.name if lead else None,
            lead_status=lead.status if lead else None,
            member_id=member.id if member else None,
            member_name=_member_name(member),
            last_message_at=c.last_message_at,
            last_message_preview=c.last_message_preview,
            unread_count=c.unread_count,
            window_open=closes is not None and closes > utcnow(),
            window_closes_at=closes,
            opted_out=c.opted_out_at is not None,
        )

    async def conversations(
        self, ctx: RequestContext, *, q: str | None, unread_only: bool, limit: int
    ) -> list[ConversationOut]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            query = self._scoped_convs(ctx)
            if unread_only:
                query = query.where(WhatsAppConversation.unread_count > 0)
            if q:
                like = f"%{q.strip().lower()}%"
                digits = "".join(ch for ch in q if ch.isdigit())
                conds = [
                    func.lower(WhatsAppConversation.contact_name).like(like),
                    func.lower(Lead.name).like(like),
                ]
                if len(digits) >= 4:
                    conds.append(WhatsAppConversation.contact_phone.like(f"%{digits}%"))
                query = query.where(or_(*conds))
            rows = (
                (
                    await s.execute(
                        query.order_by(
                            WhatsAppConversation.last_message_at.desc().nulls_last()
                        ).limit(limit)
                    )
                )
                .tuples()
                .all()
            )
            return [self._conv_out(c, lead, m) for c, lead, m in rows]

    async def _detail(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        c: WhatsAppConversation,
        lead: Lead | None,
        member: Member | None,
    ) -> ConversationDetailOut:
        acct = await self._account(s, ctx.tenant_id)
        msgs = list(
            await s.scalars(
                select(WhatsAppMessage)
                .where(
                    WhatsAppMessage.gym_id == ctx.tenant_id,
                    WhatsAppMessage.conversation_id == c.id,
                )
                .order_by(WhatsAppMessage.created_at.desc())
                .limit(200)
            )
        )
        msgs.reverse()
        senders = await user_names(s, {m.sent_by for m in msgs})
        return ConversationDetailOut(
            **self._conv_out(c, lead, member).model_dump(),
            messages=[
                MessageOut(
                    id=m.id,
                    direction=m.direction,
                    type=m.type,
                    body=m.body,
                    template_name=m.template_name,
                    status=m.status,
                    error=m.error,
                    sent_by_name=senders.get(m.sent_by) if m.sent_by else None,
                    created_at=m.created_at,
                    sent_at=m.sent_at,
                    status_at=m.status_at,
                )
                for m in msgs
            ],
            rules=send_rules(c, lead, acct is not None and acct.status != "disconnected"),
        )

    async def _conv_row(
        self, s: AsyncSession, ctx: RequestContext, conv_id: uuid.UUID
    ) -> tuple[WhatsAppConversation, Lead | None, Member | None]:
        row = (
            await s.execute(self._scoped_convs(ctx).where(WhatsAppConversation.id == conv_id))
        ).first()
        if row is None:
            raise NotFoundError("Conversation not found")
        return row[0], row[1], row[2]

    async def conversation(self, ctx: RequestContext, conv_id: uuid.UUID) -> ConversationDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c, lead, member = await self._conv_row(s, ctx, conv_id)
            return await self._detail(s, ctx, c, lead, member)

    async def mark_read(self, ctx: RequestContext, conv_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c, _, _ = await self._conv_row(s, ctx, conv_id)
            c.unread_count = 0

    async def _lead(self, s: AsyncSession, ctx: RequestContext, lead_id: uuid.UUID) -> Lead:
        q = select(Lead).where(Lead.gym_id == ctx.tenant_id, Lead.id == lead_id)
        if ctx.branch_scope is not None:
            q = q.where(or_(Lead.branch_id.is_(None), Lead.branch_id.in_(ctx.branch_scope)))
        lead: Lead | None = await s.scalar(q)
        if lead is None:
            raise NotFoundError("Enquiry not found")
        return lead

    async def _lead_conv(self, s: AsyncSession, lead: Lead) -> WhatsAppConversation | None:
        conv: WhatsAppConversation | None = await s.scalar(
            select(WhatsAppConversation)
            .where(
                WhatsAppConversation.gym_id == lead.gym_id,
                or_(
                    WhatsAppConversation.lead_id == lead.id,
                    WhatsAppConversation.contact_phone == lead.phone,
                )
                if lead.phone
                else WhatsAppConversation.lead_id == lead.id,
            )
            .order_by(WhatsAppConversation.lead_id.is_(None))
            .limit(1)
        )
        return conv

    async def lead_conversation(
        self, ctx: RequestContext, lead_id: uuid.UUID
    ) -> LeadConversationOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            lead = await self._lead(s, ctx, lead_id)
            conv = await self._lead_conv(s, lead)
            acct = await self._account(s, ctx.tenant_id)
            connected = acct is not None and acct.status != "disconnected"
            if conv is None:
                rules = send_rules(None, lead, connected)
                if lead.phone is None:
                    rules = SendRules(
                        account_connected=connected,
                        can_text=False,
                        can_template=False,
                        blocked_reason="Add a phone number to message this enquiry.",
                    )
                return LeadConversationOut(conversation=None, rules=rules)
            member = await s.get(Member, conv.member_id) if conv.member_id is not None else None
            detail = await self._detail(s, ctx, conv, lead, member)
            return LeadConversationOut(conversation=detail, rules=detail.rules)

    # --- sending -------------------------------------------------------------------------

    async def send_to_lead(
        self, ctx: RequestContext, lead_id: uuid.UUID, body: SendBody
    ) -> MessageOut:
        async def resolve(
            s: AsyncSession,
        ) -> tuple[WhatsAppConversation, Lead | None]:
            lead = await self._lead(s, ctx, lead_id)
            if not lead.phone:
                raise ValidationFailedError("This enquiry has no phone number", field="phone")
            conv = await self._lead_conv(s, lead)
            if conv is None:
                conv = WhatsAppConversation(
                    gym_id=lead.gym_id,
                    contact_phone=lead.phone,
                    contact_name=lead.name,
                    lead_id=lead.id,
                )
                s.add(conv)
                await s.flush()
            elif conv.lead_id is None and conv.member_id is None:
                conv.lead_id = lead.id
            return conv, lead

        return await self._send(ctx, body, resolve)

    async def send_to_conversation(
        self, ctx: RequestContext, conv_id: uuid.UUID, body: SendBody
    ) -> MessageOut:
        async def resolve(
            s: AsyncSession,
        ) -> tuple[WhatsAppConversation, Lead | None]:
            c, lead, _ = await self._conv_row(s, ctx, conv_id)
            return c, lead

        return await self._send(ctx, body, resolve)

    async def _send(
        self,
        ctx: RequestContext,
        body: SendBody,
        resolve: Callable[[AsyncSession], Awaitable[tuple[WhatsAppConversation, Lead | None]]],
    ) -> MessageOut:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            acct, creds = await self.creds_in(s, gym_id)
            conv, lead = await resolve(s)
            rules = send_rules(conv, lead, True)
            params: list[str] = []
            if body.text is not None:
                if not rules.can_text:
                    raise ConflictError(rules.blocked_reason or "Can't send", code="WINDOW_CLOSED")
                text_body, kind, tpl_name, language = body.text, "text", None, None
            else:
                if not rules.can_template:
                    raise ConflictError(
                        rules.blocked_reason or "Can't send", code="CONSENT_REQUIRED"
                    )
                q = select(WhatsAppTemplate).where(
                    WhatsAppTemplate.gym_id == gym_id,
                    WhatsAppTemplate.name == body.template_name,
                    WhatsAppTemplate.status == "approved",
                )
                if body.language:
                    q = q.where(WhatsAppTemplate.language == body.language)
                tpl = await s.scalar(q.limit(1))
                if tpl is None:
                    raise ValidationFailedError(
                        "That template isn't approved (sync templates and try again)",
                        field="template_name",
                    )
                if len(body.params) != tpl.param_count:
                    raise ValidationFailedError(
                        f"This template needs {tpl.param_count} value(s)", field="params"
                    )
                params = body.params
                text_body = render_template(tpl.body, params) or tpl.name
                kind, tpl_name, language = "template", tpl.name, tpl.language
            msg = WhatsAppMessage(
                gym_id=gym_id,
                conversation_id=conv.id,
                direction="out",
                type=kind,
                body=text_body,
                template_name=tpl_name,
                status="queued",
                sent_by=ctx.user_id,
            )
            s.add(msg)
            await s.flush()
            msg_id, conv_id, to = msg.id, conv.id, conv.contact_phone
            lead_id = lead.id if lead else None
            acct_id = acct.id

        wamid: str | None = None
        error: WhatsAppError | None = None
        try:
            if kind == "text":
                wamid = await self.res.whatsapp.send_text(creds, to, text_body)
            else:
                assert tpl_name is not None and language is not None
                wamid = await self.res.whatsapp.send_template(creds, to, tpl_name, language, params)
        except WhatsAppError as exc:
            error = exc
            logger.warning("whatsapp_send_failed", code=exc.code, gym_id=str(gym_id))

        async with self.res.db.tenant_transaction(gym_id) as s:
            now = utcnow()
            msg = await s.get_one(WhatsAppMessage, msg_id)
            conv = await s.get_one(WhatsAppConversation, conv_id)
            if wamid is not None:
                msg.status, msg.wamid, msg.sent_at, msg.status_at = "sent", wamid, now, now
            else:
                msg.status, msg.error, msg.status_at = "failed", str(error)[:300], now
            conv.last_message_at, conv.last_message_preview = now, _preview(text_body)
            acct = await s.get_one(WhatsAppAccount, acct_id)
            if error is not None and error.code == 190:
                acct.status, acct.last_error = "error", str(error)[:300]
            elif wamid is not None and acct.status == "error":
                acct.status, acct.last_error = "active", None
            if lead_id is not None and wamid is not None:
                lead = await s.get_one(Lead, lead_id)
                lead.last_contacted_at = now
                if lead.status == "new":
                    add_activity(
                        s,
                        lead,
                        "status",
                        None,
                        data={"from": "new", "to": "contacted", "via": "whatsapp"},
                        actor=ctx.user_id,
                    )
                    lead.status = "contacted"
            await s.flush()
            await s.refresh(msg)
            senders = await user_names(s, {msg.sent_by})
            return MessageOut(
                id=msg.id,
                direction="out",
                type=msg.type,
                body=msg.body,
                template_name=msg.template_name,
                status=msg.status,
                error=msg.error,
                sent_by_name=senders.get(ctx.user_id),
                created_at=msg.created_at,
                sent_at=msg.sent_at,
                status_at=msg.status_at,
            )

    # --- development simulator -----------------------------------------------------------

    async def simulate_inbound(self, ctx: RequestContext, body: SimulateInbound) -> None:
        if self.res.settings.whatsapp_provider != "fake":
            raise NotFoundError("Not available")
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            acct, _ = await self.creds_in(s, ctx.tenant_id)
            pnid = acct.phone_number_id
        batch = PhoneBatch(
            pnid,
            messages=[
                InboundMessage(
                    wamid=f"wamid.SIM{uuid.uuid4().hex}",
                    phone=body.phone,
                    name=body.name,
                    type="text",
                    text=body.text,
                    at=utcnow(),
                )
            ],
        )
        await ingest(self.res, [batch])


# --- webhook ingestion -------------------------------------------------------------------------


async def ingest(res: Resources, batches: list[PhoneBatch]) -> int:
    """Store inbound messages and delivery receipts. Returns the number of new messages."""
    stored = 0
    for batch in batches:
        cred = await resolve_credential(res, KIND, lookup_key(batch.phone_number_id))
        if cred is None:
            logger.warning("whatsapp_unknown_number", phone_number_id=batch.phone_number_id)
            continue
        async with res.db.tenant_transaction(cred.gym_id) as s:
            acct = await s.get(WhatsAppAccount, cred.subject_id)
            if acct is None or acct.status == "disconnected":
                continue
            for m in batch.messages:
                stored += await _inbound(s, cred.gym_id, m)
            for st in batch.statuses:
                await _status(s, cred.gym_id, st)
    return stored


async def _conversation(
    s: AsyncSession, gym_id: uuid.UUID, phone: str, name: str | None
) -> WhatsAppConversation:
    await s.execute(
        insert(WhatsAppConversation)
        .values(id=new_id(), gym_id=gym_id, contact_phone=phone, contact_name=name)
        .on_conflict_do_nothing(index_elements=["gym_id", "contact_phone"])
    )
    conv = await s.scalar(
        select(WhatsAppConversation)
        .where(WhatsAppConversation.gym_id == gym_id, WhatsAppConversation.contact_phone == phone)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert conv is not None
    return conv


async def _link(
    s: AsyncSession, gym_id: uuid.UUID, conv: WhatsAppConversation, m: InboundMessage
) -> Lead | None:
    """Attach the conversation to a member or an open enquiry; create an enquiry if neither."""
    if conv.lead_id is not None:
        lead: Lead | None = await s.get(Lead, conv.lead_id)
        return lead
    if conv.member_id is not None:
        return None
    member_id = await s.scalar(
        select(Member.id).where(
            Member.gym_id == gym_id, Member.phone == m.phone, Member.deleted_at.is_(None)
        )
    )
    if member_id is not None:
        conv.member_id = member_id
        return None
    lead = await s.scalar(
        select(Lead)
        .where(Lead.gym_id == gym_id, Lead.phone == m.phone, Lead.status.in_(OPEN_STATUSES))
        .order_by(Lead.created_at.desc())
        .limit(1)
    )
    if lead is None:
        lead = Lead(
            gym_id=gym_id,
            name=m.name or m.phone,
            phone=m.phone,
            source="whatsapp",
            status="new",
        )
        s.add(lead)
        await s.flush()
        add_activity(
            s,
            lead,
            "created",
            f"First message on WhatsApp: {_preview(m.text)}",
            data={"source": "whatsapp"},
        )
    conv.lead_id = lead.id
    return lead


async def _inbound(s: AsyncSession, gym_id: uuid.UUID, m: InboundMessage) -> int:
    conv = await _conversation(s, gym_id, m.phone, m.name)
    new = await s.scalar(
        insert(WhatsAppMessage)
        .values(
            id=new_id(),
            gym_id=gym_id,
            conversation_id=conv.id,
            direction="in",
            wamid=m.wamid,
            type=m.type,
            body=m.text,
            status="received",
            sent_at=m.at,
            status_at=m.at,
        )
        .on_conflict_do_nothing(
            index_elements=["gym_id", "wamid"], index_where=text("wamid IS NOT NULL")
        )
        .returning(WhatsAppMessage.id)
    )
    if new is None:
        return 0  # duplicate delivery
    conv.last_inbound_at = max(filter(None, (conv.last_inbound_at, m.at)))
    conv.last_message_at = max(filter(None, (conv.last_message_at, m.at)))
    conv.last_message_preview = _preview(m.text)
    conv.unread_count += 1
    if m.name and not conv.contact_name:
        conv.contact_name = m.name
    lead = await _link(s, gym_id, conv, m)

    word = " ".join(m.text.upper().split()) if m.type == "text" else ""
    now = utcnow()
    if word in STOP_WORDS and conv.opted_out_at is None:
        conv.opted_out_at = now
        if lead is not None:
            lead.whatsapp_opt_out_at = now
            add_activity(s, lead, "opt_out", "Replied STOP on WhatsApp")
    elif word in START_WORDS:
        conv.opted_out_at = None
        if lead is not None:
            lead.whatsapp_opt_in_at, lead.whatsapp_opt_out_at = now, None
            add_activity(s, lead, "opt_in", "Replied START on WhatsApp")
    if lead is not None:
        lead.updated_at = now
        if word not in STOP_WORDS and word not in START_WORDS:
            await _tell_owner(s, gym_id, conv, lead, m)
    return 1


async def _tell_owner(
    s: AsyncSession, gym_id: uuid.UUID, conv: WhatsAppConversation, lead: Lead, m: InboundMessage
) -> None:
    """Ping the enquiry's owner (at most once an hour per conversation)."""
    from app.modules.notifications.service import notify, staff_user

    user_id = await staff_user(s, gym_id, lead.assigned_to)
    if user_id is None:
        return
    await notify(
        s,
        gym_id=gym_id,
        user_id=user_id,
        type="whatsapp.message_received",
        variables={"contact": lead.name, "preview": _preview(m.text) or "(attachment)"},
        data={"lead_id": str(lead.id), "href": f"/gym/leads/{lead.id}"},
        dedupe_key=f"wa:{conv.id}:{m.at:%Y%m%d%H}",
    )


async def _status(s: AsyncSession, gym_id: uuid.UUID, st: StatusUpdate) -> None:
    await _delivery_status(s, gym_id, st)
    msg = await s.scalar(
        select(WhatsAppMessage)
        .where(
            WhatsAppMessage.gym_id == gym_id,
            WhatsAppMessage.wamid == st.wamid,
            WhatsAppMessage.direction == "out",
        )
        .with_for_update()
    )
    if msg is None or msg.status == "failed":
        return
    if st.status == "failed":
        if msg.status != "read":
            msg.status, msg.error, msg.status_at = "failed", st.error, st.at
        return
    if _RANK.get(st.status, -1) > _RANK.get(msg.status, -1):
        msg.status, msg.status_at = st.status, st.at


async def _delivery_status(s: AsyncSession, gym_id: uuid.UUID, st: StatusUpdate) -> None:
    """Receipts for notification templates also advance the delivery log (ADR-039)."""
    from app.modules.notifications.models import NotificationDelivery

    d = await s.scalar(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.gym_id == gym_id,
            NotificationDelivery.provider_ref == st.wamid,
            NotificationDelivery.channel == "whatsapp",
        )
        .with_for_update()
    )
    if d is None or d.status in ("failed", "skipped"):
        return
    if st.status == "failed":
        if d.status != "read":
            d.status, d.last_error = "failed", (st.error or "WhatsApp couldn't deliver it")[:300]
    elif _RANK.get(st.status, -1) > _RANK.get(d.status, -1):
        d.status = st.status
