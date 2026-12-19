"""Notification settings APIs (Phase 15, ADR-039): personal channel preferences and push
devices (/me), gym message templates and the delivery log (/gym)."""

import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.auth.models import User
from app.modules.notifications.catalog import TYPES, Channel, default_enabled
from app.modules.notifications.models import (
    MessageTemplate,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    PushSubscription,
)
from app.modules.notifications.render import unknown_variables
from app.modules.notifications.schemas import (
    ChannelAvailability,
    DeliveryOut,
    DeliveryStatsOut,
    MessageTemplateOut,
    MessageTemplatesOut,
    MessageTemplateUpdate,
    NotificationTypeOut,
    PreferencesOut,
    PreferencesUpdate,
    PushSubscribeBody,
    TypePreferenceOut,
    WaTemplateOption,
)
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService
from app.security.context import RequestContext

MAX_DEVICES_PER_USER = 10


def _audience(ctx: RequestContext) -> str:
    return "member" if ctx.kind == "member" else "staff"


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


class NotificationSettingsService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- shared: what can actually be delivered in this gym ---------------------------------

    async def _whatsapp_ready(self, s: AsyncSession, gym_id: uuid.UUID) -> bool:
        from app.modules.whatsapp.models import WhatsAppAccount

        if self.res.settings.whatsapp_provider == "disabled":
            return False
        if not (await EntitlementService(self.res).get(gym_id)).enabled(F.WHATSAPP.value):
            return False
        status = await s.scalar(
            select(WhatsAppAccount.status).where(WhatsAppAccount.gym_id == gym_id)
        )
        return status == "active"

    def _email_ready(self) -> bool:
        return self.res.settings.email_backend != "memory"

    # --- /me preferences --------------------------------------------------------------------

    async def preferences(self, ctx: RequestContext) -> PreferencesOut:
        audience = _audience(ctx)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            email = await s.scalar(select(User.email).where(User.id == ctx.user_id))
            wa_ready = await self._whatsapp_ready(s, ctx.tenant_id)
            mapped = set(
                await s.scalars(
                    select(MessageTemplate.type).where(
                        MessageTemplate.gym_id == ctx.tenant_id,
                        MessageTemplate.channel == "whatsapp",
                        MessageTemplate.enabled.is_(True),
                        MessageTemplate.wa_template_name.is_not(None),
                    )
                )
            )
            prefs = {
                (p.type, p.channel): p.enabled
                for p in await s.scalars(
                    select(NotificationPreference).where(
                        NotificationPreference.gym_id == ctx.tenant_id,
                        NotificationPreference.user_id == ctx.user_id,
                    )
                )
            }
            devices = int(
                await s.scalar(
                    select(func.count()).where(
                        PushSubscription.gym_id == ctx.tenant_id,
                        PushSubscription.user_id == ctx.user_id,
                    )
                )
                or 0
            )
        push_key = self.res.push.public_key if self.res.push else None
        channels = [
            ChannelAvailability(
                channel="email",
                available=bool(email) and self._email_ready(),
                reason=None if email else "Add an email address to your account to get emails.",
            ),
            ChannelAvailability(
                channel="whatsapp",
                available=wa_ready and bool(mapped),
                reason=None
                if wa_ready and mapped
                else "Your gym doesn't send notifications on WhatsApp yet.",
            ),
            ChannelAvailability(
                channel="push",
                available=push_key is not None,
                reason=None if push_key else "Push notifications aren't set up on this server.",
            ),
        ]

        def state(t_key: str, channel: Channel) -> bool:
            return prefs.get((t_key, channel), default_enabled(TYPES[t_key], channel))

        types = [
            TypePreferenceOut(
                type=t.key,
                label=t.label,
                description=t.description,
                email=state(t.key, "email"),
                whatsapp=state(t.key, "whatsapp") and t.key in mapped,
                push=state(t.key, "push"),
            )
            for t in TYPES.values()
            if t.audience == audience
        ]
        return PreferencesOut(
            channels=channels, types=types, push_public_key=push_key, push_devices=devices
        )

    async def update_preferences(self, ctx: RequestContext, body: PreferencesUpdate) -> None:
        audience = _audience(ctx)
        for item in body.items:
            spec = TYPES.get(item.type)
            if spec is None or spec.audience != audience:
                raise ValidationFailedError(f"Unknown notification type {item.type}", field="items")
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            for item in body.items:
                stmt = insert(NotificationPreference).values(
                    gym_id=ctx.tenant_id,
                    user_id=ctx.user_id,
                    type=item.type,
                    channel=item.channel,
                    enabled=item.enabled,
                )
                await s.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["gym_id", "user_id", "type", "channel"],
                        set_={"enabled": stmt.excluded.enabled, "updated_at": utcnow()},
                    )
                )

    # --- /me push devices -------------------------------------------------------------------

    async def subscribe_push(self, ctx: RequestContext, body: PushSubscribeBody) -> None:
        if self.res.push is None:
            raise ConflictError(
                "Push notifications aren't set up on this server", code="PUSH_NOT_CONFIGURED"
            )
        h = endpoint_hash(body.endpoint)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            # One endpoint = one browser; if someone else signed in on it before, it's theirs now.
            await s.execute(
                delete(PushSubscription).where(
                    PushSubscription.gym_id == ctx.tenant_id, PushSubscription.endpoint_hash == h
                )
            )
            existing = list(
                await s.scalars(
                    select(PushSubscription)
                    .where(
                        PushSubscription.gym_id == ctx.tenant_id,
                        PushSubscription.user_id == ctx.user_id,
                    )
                    .order_by(PushSubscription.created_at)
                )
            )
            for old in existing[: max(0, len(existing) - MAX_DEVICES_PER_USER + 1)]:
                await s.delete(old)
            s.add(
                PushSubscription(
                    gym_id=ctx.tenant_id,
                    user_id=ctx.user_id,
                    endpoint=body.endpoint,
                    endpoint_hash=h,
                    p256dh=body.keys.p256dh,
                    auth=body.keys.auth,
                    user_agent=body.user_agent,
                )
            )

    async def unsubscribe_push(self, ctx: RequestContext, endpoint: str) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await s.execute(
                delete(PushSubscription).where(
                    PushSubscription.gym_id == ctx.tenant_id,
                    PushSubscription.user_id == ctx.user_id,
                    PushSubscription.endpoint_hash == endpoint_hash(endpoint),
                )
            )

    # --- /gym message templates -------------------------------------------------------------

    async def templates(self, ctx: RequestContext) -> MessageTemplatesOut:
        from app.modules.whatsapp.models import WhatsAppTemplate

        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            rows = list(
                await s.scalars(
                    select(MessageTemplate).where(MessageTemplate.gym_id == ctx.tenant_id)
                )
            )
            names = dict(
                (
                    await s.execute(
                        select(User.id, User.full_name).where(
                            User.id.in_({r.updated_by for r in rows if r.updated_by})
                        )
                    )
                )
                .tuples()
                .all()
            )
            wa_ready = await self._whatsapp_ready(s, ctx.tenant_id)
            wa = (
                list(
                    await s.scalars(
                        select(WhatsAppTemplate)
                        .where(
                            WhatsAppTemplate.gym_id == ctx.tenant_id,
                            WhatsAppTemplate.status == "approved",
                        )
                        .order_by(WhatsAppTemplate.name, WhatsAppTemplate.language)
                    )
                )
                if wa_ready
                else []
            )
        by_type: dict[str, list[MessageTemplateOut]] = {}
        for r in rows:
            by_type.setdefault(r.type, []).append(
                MessageTemplateOut(
                    channel=r.channel,
                    enabled=r.enabled,
                    subject=r.subject,
                    body=r.body,
                    wa_template_name=r.wa_template_name,
                    wa_language=r.wa_language,
                    wa_params=list(r.wa_params or []),
                    updated_at=r.updated_at,
                    updated_by_name=names.get(r.updated_by) if r.updated_by else None,
                )
            )
        return MessageTemplatesOut(
            types=[
                NotificationTypeOut(
                    type=t.key,
                    audience=t.audience,
                    label=t.label,
                    description=t.description,
                    variables=list(t.variables),
                    default_title=t.title,
                    default_body=t.body,
                    email_default=t.email,
                    push_default=t.push,
                    overrides=by_type.get(t.key, []),
                )
                for t in TYPES.values()
            ],
            whatsapp_connected=wa_ready,
            whatsapp_templates=[
                WaTemplateOption(
                    name=w.name, language=w.language, param_count=w.param_count, body=w.body
                )
                for w in wa
            ],
            email_configured=self._email_ready(),
            push_configured=self.res.push is not None,
        )

    async def save_template(
        self, ctx: RequestContext, type_: str, channel: Channel, body: MessageTemplateUpdate
    ) -> None:
        from app.modules.whatsapp.models import WhatsAppTemplate

        spec = TYPES.get(type_)
        if spec is None:
            raise NotFoundError("Unknown notification type")
        if channel == "in_app" and not body.enabled:
            raise ValidationFailedError(
                "The in-app notification is always kept; switch off the other channels instead",
                field="enabled",
            )
        subject = (body.subject or "").strip() or None
        text = (body.body or "").strip() or None
        wa_name = wa_lang = None
        params: list[str] = []
        if channel in ("in_app", "email"):
            for name, value in (("subject", subject), ("body", text)):
                bad = unknown_variables(value or "", spec.variables)
                if bad:
                    raise ValidationFailedError(
                        "Unknown placeholder(s): " + ", ".join("{" + b + "}" for b in bad),
                        field=name,
                    )
        elif channel == "whatsapp":
            subject = text = None
            if body.enabled:
                if not body.wa_template_name or not body.wa_language:
                    raise ValidationFailedError(
                        "Choose an approved WhatsApp template", field="wa_template_name"
                    )
                wa_name, wa_lang = body.wa_template_name, body.wa_language
                params = [p.strip() for p in body.wa_params]
                bad = sorted({p for p in params if p not in spec.variables})
                if bad:
                    raise ValidationFailedError(
                        "Unknown value(s): " + ", ".join(bad), field="wa_params"
                    )
        else:  # push uses the in-app wording; only on/off is configurable
            subject = text = None

        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if wa_name:
                approved = await s.scalar(
                    select(WhatsAppTemplate).where(
                        WhatsAppTemplate.gym_id == ctx.tenant_id,
                        WhatsAppTemplate.name == wa_name,
                        WhatsAppTemplate.language == wa_lang,
                        WhatsAppTemplate.status == "approved",
                    )
                )
                if approved is None:
                    raise ValidationFailedError(
                        "That template isn't approved (sync templates under WhatsApp setup)",
                        field="wa_template_name",
                    )
                if len(params) != approved.param_count:
                    raise ValidationFailedError(
                        f"{approved.name} has {approved.param_count} placeholder(s); "
                        f"map {approved.param_count} value(s)",
                        field="wa_params",
                    )
            values = {
                "enabled": body.enabled,
                "subject": subject,
                "body": text,
                "wa_template_name": wa_name,
                "wa_language": wa_lang,
                "wa_params": params or None,
                "updated_by": ctx.user_id,
            }
            stmt = insert(MessageTemplate).values(
                gym_id=ctx.tenant_id, type=type_, channel=channel, **values
            )
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=["gym_id", "type", "channel"],
                    set_={**values, "updated_at": utcnow()},
                )
            )

    async def reset_template(self, ctx: RequestContext, type_: str, channel: Channel) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await s.execute(
                delete(MessageTemplate).where(
                    MessageTemplate.gym_id == ctx.tenant_id,
                    MessageTemplate.type == type_,
                    MessageTemplate.channel == channel,
                )
            )

    # --- /gym delivery log ------------------------------------------------------------------

    async def deliveries(
        self,
        ctx: RequestContext,
        *,
        status: str | None,
        channel: str | None,
        type_: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[DeliveryOut], int]:
        conds = [NotificationDelivery.gym_id == ctx.tenant_id]
        if status:
            conds.append(NotificationDelivery.status == status)
        if channel:
            conds.append(NotificationDelivery.channel == channel)
        if type_:
            conds.append(Notification.type == type_)
        base = (
            select(NotificationDelivery, Notification.type, Notification.title, User.full_name)
            .join(
                Notification,
                (Notification.id == NotificationDelivery.notification_id)
                & (Notification.gym_id == NotificationDelivery.gym_id),
            )
            .outerjoin(User, User.id == Notification.user_id)
            .where(*conds)
        )
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            total = int(await s.scalar(select(func.count()).select_from(base.subquery())) or 0)
            rows = (
                (
                    await s.execute(
                        base.order_by(NotificationDelivery.created_at.desc())
                        .offset((page - 1) * page_size)
                        .limit(page_size)
                    )
                )
                .tuples()
                .all()
            )
            items = [
                DeliveryOut(
                    id=d.id,
                    notification_id=d.notification_id,
                    type=t,
                    type_label=TYPES[t].label if t in TYPES else t,
                    title=title,
                    recipient_name=name,
                    recipient=d.recipient,
                    channel=d.channel,
                    status=d.status,
                    attempts=d.attempts,
                    next_attempt_at=d.next_attempt_at if d.status == "queued" else None,
                    last_error=d.last_error,
                    sent_at=d.sent_at,
                    created_at=d.created_at,
                    updated_at=d.updated_at,
                )
                for d, t, title, name in rows
            ]
        return items, total

    async def delivery_stats(self, ctx: RequestContext, hours: int = 24) -> DeliveryStatsOut:
        since = utcnow() - timedelta(hours=hours)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            counts = dict(
                (
                    await s.execute(
                        select(NotificationDelivery.status, func.count())
                        .where(
                            NotificationDelivery.gym_id == ctx.tenant_id,
                            NotificationDelivery.created_at >= since,
                        )
                        .group_by(NotificationDelivery.status)
                    )
                )
                .tuples()
                .all()
            )
        return DeliveryStatsOut(
            window_hours=hours,
            queued=counts.get("queued", 0) + counts.get("sending", 0),
            sent=counts.get("sent", 0) + counts.get("delivered", 0) + counts.get("read", 0),
            failed=counts.get("failed", 0),
            skipped=counts.get("skipped", 0),
        )

    async def retry(self, ctx: RequestContext, delivery_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            d = await s.scalar(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.gym_id == ctx.tenant_id,
                    NotificationDelivery.id == delivery_id,
                )
                .with_for_update()
            )
            if d is None:
                raise NotFoundError("Delivery not found")
            if d.status not in ("failed", "skipped"):
                raise ConflictError(
                    "Only failed or skipped deliveries can be retried",
                    code="DELIVERY_NOT_RETRYABLE",
                )
            d.status, d.attempts, d.last_error = "queued", 0, None
            d.next_attempt_at, d.claimed_at = utcnow(), None
