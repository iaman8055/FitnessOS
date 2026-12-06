"""Delivery worker (Phase 15, ADR-039): sends queued email / WhatsApp / Web Push deliveries.

Per gym: claim due rows (``FOR UPDATE SKIP LOCKED``, status → ``sending``), send each OUTSIDE a
database transaction, then record the outcome. Retryable failures back off (1 min, 5 min,
30 min, 2 h, 6 h) up to ``NOTIFICATION_MAX_ATTEMPTS``; anything else fails at once with the
reason kept for the delivery log. Rows stuck in ``sending`` (worker died mid-send) are put back
after 10 minutes, so delivery is at-least-once.
"""

import smtplib
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.resources import Resources
from app.integrations.email.base import OutgoingEmail
from app.integrations.push.webpush import PushError, PushTarget
from app.integrations.whatsapp.base import WhatsAppCreds, WhatsAppError, render_template
from app.modules.auth.models import User
from app.modules.members.models import Member
from app.modules.notifications.catalog import TYPES
from app.modules.notifications.models import (
    MessageTemplate,
    Notification,
    NotificationDelivery,
    PushSubscription,
)
from app.modules.notifications.render import render
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.tenants.models import Gym, GymStatus, GymUser

logger = structlog.stdlib.get_logger(__name__)

BACKOFF_SECONDS = (60, 300, 1800, 7200, 21600)
CLAIM_BATCH = 100
STALE_SENDING = timedelta(minutes=10)


class SkipDeliveryError(Exception):
    """Nothing to send (no address, channel off, contact opted out): final, not an error."""


class DeliveryError(Exception):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class Job:
    delivery_id: uuid.UUID
    channel: str
    title: str
    body: str
    data: dict[str, Any]
    audience: str
    email: str | None = None
    subject: str | None = None
    wa_creds: WhatsAppCreds | None = None
    wa_phone: str | None = None
    wa_template: tuple[str, str, list[str], str | None] | None = None  # name, lang, params, body
    wa_conversation_id: uuid.UUID | None = None
    push_targets: list[tuple[uuid.UUID, PushTarget]] = field(default_factory=list)


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:2]}***@{domain}"[:64]


def mask_phone(phone: str) -> str:
    return f"{phone[:3]}*****{phone[-3:]}"


async def dispatch_all(res: Resources) -> dict[str, int]:
    totals = {"gyms": 0, "sent": 0, "retry": 0, "failed": 0, "skipped": 0}
    async with res.db.global_transaction() as s:
        gyms = list(await s.scalars(select(Gym.id).where(Gym.status != GymStatus.CLOSED)))
    for gym_id in gyms:
        try:
            for key, n in (await dispatch_gym(res, gym_id)).items():
                totals[key] = totals.get(key, 0) + n
            totals["gyms"] += 1
        except Exception:
            logger.exception("notification_dispatch_failed", gym_id=str(gym_id))
    return totals


async def dispatch_gym(res: Resources, gym_id: uuid.UUID) -> dict[str, int]:
    now = utcnow()
    async with res.db.tenant_transaction(gym_id) as s:
        await s.execute(
            update(NotificationDelivery)
            .where(
                NotificationDelivery.gym_id == gym_id,
                NotificationDelivery.status == "sending",
                NotificationDelivery.claimed_at < now - STALE_SENDING,
            )
            .values(status="queued", next_attempt_at=now)
        )
        rows = list(
            await s.scalars(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.gym_id == gym_id,
                    NotificationDelivery.status == "queued",
                    NotificationDelivery.next_attempt_at <= now,
                )
                .order_by(NotificationDelivery.next_attempt_at)
                .limit(CLAIM_BATCH)
                .with_for_update(skip_locked=True)
            )
        )
        for d in rows:
            d.status, d.claimed_at, d.attempts = "sending", now, d.attempts + 1
        claimed = [d.id for d in rows]
    counts: dict[str, int] = {}
    for delivery_id in claimed:
        outcome = await deliver(res, gym_id, delivery_id)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


async def deliver(res: Resources, gym_id: uuid.UUID, delivery_id: uuid.UUID) -> str:
    """Send one claimed delivery; returns sent | retry | failed | skipped."""
    try:
        async with res.db.tenant_transaction(gym_id) as s:
            job = await _prepare(res, s, gym_id, delivery_id)
    except SkipDeliveryError as exc:
        return await _finish(res, gym_id, delivery_id, "skipped", error=str(exc))
    except DeliveryError as exc:
        return await _finish(res, gym_id, delivery_id, "failed", error=str(exc))

    try:
        ref = await _send(res, job)
    except SkipDeliveryError as exc:
        return await _finish(res, gym_id, delivery_id, "skipped", error=str(exc))
    except DeliveryError as exc:
        return await _finish(
            res, gym_id, delivery_id, "retry" if exc.retryable else "failed", error=str(exc)
        )
    except Exception as exc:  # unexpected: retry, but keep the type for the log
        logger.exception("notification_send_crashed", delivery_id=str(delivery_id))
        return await _finish(res, gym_id, delivery_id, "retry", error=type(exc).__name__)
    return await _finish(res, gym_id, delivery_id, "sent", ref=ref, job=job)


async def _prepare(
    res: Resources, s: AsyncSession, gym_id: uuid.UUID, delivery_id: uuid.UUID
) -> Job:
    d = await s.get_one(NotificationDelivery, delivery_id)
    n = await s.get_one(Notification, d.notification_id)
    user = await s.get(User, n.user_id)
    if user is None or user.status != "active":
        raise SkipDeliveryError("The recipient's account is not active")
    spec = TYPES.get(n.type)
    audience = spec.audience if spec else "member"
    data = n.data or {}
    values: dict[str, object] = dict(data.get("vars") or {})
    tpl = await s.scalar(
        select(MessageTemplate).where(
            MessageTemplate.gym_id == gym_id,
            MessageTemplate.type == n.type,
            MessageTemplate.channel == d.channel,
        )
    )
    if tpl is not None and not tpl.enabled:
        raise SkipDeliveryError("The gym turned this channel off for this notification")
    job = Job(d.id, d.channel, n.title, n.body, data, audience)

    if d.channel == "email":
        if not user.email:
            raise SkipDeliveryError("No email address")
        job.email = user.email
        job.subject = render(tpl.subject, values) if tpl and tpl.subject else n.title
        if tpl and tpl.body:
            job.body = render(tpl.body, values)
        d.recipient = mask_email(user.email)
    elif d.channel == "whatsapp":
        await _prepare_whatsapp(res, s, gym_id, job, n, user, tpl, values)
        d.recipient = mask_phone(job.wa_phone or "")
    elif d.channel == "push":
        if res.push is None:
            raise SkipDeliveryError("Push isn't configured on this server")
        subs = list(
            await s.scalars(
                select(PushSubscription).where(
                    PushSubscription.gym_id == gym_id, PushSubscription.user_id == n.user_id
                )
            )
        )
        if not subs:
            raise SkipDeliveryError("No devices subscribed to push")
        job.push_targets = [(x.id, PushTarget(x.endpoint, x.p256dh, x.auth)) for x in subs]
        d.recipient = f"{len(subs)} device(s)"
    return job


async def _prepare_whatsapp(
    res: Resources,
    s: AsyncSession,
    gym_id: uuid.UUID,
    job: Job,
    n: Notification,
    user: User,
    tpl: MessageTemplate | None,
    values: dict[str, object],
) -> None:
    from app.modules.whatsapp.models import WhatsAppTemplate
    from app.modules.whatsapp.service import WhatsAppService, _conversation

    if tpl is None or not tpl.wa_template_name or not tpl.wa_language:
        raise SkipDeliveryError("No WhatsApp template is mapped for this notification")
    if not (await EntitlementService(res).get(gym_id)).enabled(F.WHATSAPP.value):
        raise SkipDeliveryError("WhatsApp isn't included in the gym's plan")
    member = await s.scalar(
        select(Member)
        .join(GymUser, (GymUser.id == Member.gym_user_id) & (GymUser.gym_id == Member.gym_id))
        .where(Member.gym_id == gym_id, GymUser.user_id == user.id, Member.deleted_at.is_(None))
    )
    phone = (member.phone if member else None) or user.phone
    if not phone:
        raise SkipDeliveryError("No phone number")
    try:
        _, creds = await WhatsAppService(res).creds_in(s, gym_id)
    except Exception as exc:
        raise SkipDeliveryError("WhatsApp isn't connected") from exc
    approved = await s.scalar(
        select(WhatsAppTemplate).where(
            WhatsAppTemplate.gym_id == gym_id,
            WhatsAppTemplate.name == tpl.wa_template_name,
            WhatsAppTemplate.language == tpl.wa_language,
            WhatsAppTemplate.status == "approved",
        )
    )
    if approved is None:
        raise DeliveryError(f"Template {tpl.wa_template_name} ({tpl.wa_language}) isn't approved")
    params = [str(values.get(k, "")) or "-" for k in (tpl.wa_params or [])]
    if len(params) != approved.param_count:
        raise DeliveryError(
            f"Template {approved.name} needs {approved.param_count} value(s), {len(params)} mapped"
        )
    conv = await _conversation(s, gym_id, phone, user.full_name)
    if conv.opted_out_at is not None:
        raise SkipDeliveryError("They replied STOP on WhatsApp")
    if conv.member_id is None and conv.lead_id is None and member is not None:
        conv.member_id = member.id
    job.wa_creds, job.wa_phone, job.wa_conversation_id = creds, phone, conv.id
    job.wa_template = (approved.name, approved.language, params, approved.body)


def _footer(res: Resources, audience: str) -> str:
    base = res.settings.public_app_url.rstrip("/")
    where = f"{base}/m/profile" if audience == "member" else f"{base}/gym/notifications"
    return f"\n\n--\nChoose which emails you get: {where}"


async def _send(res: Resources, job: Job) -> str | None:
    if job.channel == "email":
        assert job.email and job.subject
        try:
            await res.email.send(
                OutgoingEmail(
                    to=job.email,
                    subject=job.subject,
                    text=job.body + _footer(res, job.audience),
                )
            )
        except smtplib.SMTPRecipientsRefused as exc:
            raise DeliveryError("The email address was refused") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise DeliveryError(
                f"Email server error: {type(exc).__name__}", retryable=True
            ) from exc
        return None
    if job.channel == "whatsapp":
        assert job.wa_creds and job.wa_phone and job.wa_template
        name, lang, params, _ = job.wa_template
        try:
            return await res.whatsapp.send_template(job.wa_creds, job.wa_phone, name, lang, params)
        except WhatsAppError as exc:
            raise DeliveryError(str(exc), retryable=exc.retryable) from exc
    # push
    assert res.push is not None
    payload = {
        "title": job.title,
        "body": job.body[:300],
        "url": job.data.get("href") or ("/m" if job.audience == "member" else "/gym"),
        "tag": str(job.delivery_id),
    }
    delivered, gone, retryable_error = 0, [], None
    for sub_id, target in job.push_targets:
        try:
            await res.push.send(target, payload)
            delivered += 1
        except PushError as exc:
            if exc.gone:
                gone.append(sub_id)
            elif exc.retryable:
                retryable_error = str(exc)
    job.data = {**job.data, "_gone": [str(g) for g in gone], "_ok": delivered}
    if delivered:
        return None
    if retryable_error:
        raise DeliveryError(retryable_error, retryable=True)
    raise (
        SkipDeliveryError("Every subscribed device has unsubscribed")
        if gone
        else DeliveryError("Push failed")
    )


async def _finish(
    res: Resources,
    gym_id: uuid.UUID,
    delivery_id: uuid.UUID,
    outcome: str,
    *,
    error: str | None = None,
    ref: str | None = None,
    job: Job | None = None,
) -> str:
    now = utcnow()
    async with res.db.tenant_transaction(gym_id) as s:
        d = await s.get_one(NotificationDelivery, delivery_id)
        d.last_error = error[:300] if error else None
        if outcome == "sent":
            d.status, d.sent_at, d.provider_ref = "sent", now, ref
        elif outcome == "retry":
            if d.attempts >= res.settings.notification_max_attempts:
                d.status, outcome = "failed", "failed"
            else:
                d.status = "queued"
                wait = BACKOFF_SECONDS[min(d.attempts, len(BACKOFF_SECONDS)) - 1]
                d.next_attempt_at = now + timedelta(seconds=wait)
        else:
            d.status = outcome
        if job is not None and job.channel == "push":
            gone = [uuid.UUID(x) for x in job.data.get("_gone", [])]
            if gone:
                await s.execute(
                    delete(PushSubscription).where(
                        PushSubscription.gym_id == gym_id, PushSubscription.id.in_(gone)
                    )
                )
            if outcome == "sent":
                await s.execute(
                    update(PushSubscription)
                    .where(
                        PushSubscription.gym_id == gym_id,
                        PushSubscription.id.in_([t[0] for t in job.push_targets]),
                        PushSubscription.id.not_in(gone),
                    )
                    .values(last_success_at=now)
                )
        if job is not None and job.channel == "whatsapp" and outcome == "sent" and ref:
            await _record_whatsapp(s, gym_id, job, ref)
    if outcome in ("failed", "retry"):
        logger.warning(
            "notification_delivery_problem",
            delivery_id=str(delivery_id),
            outcome=outcome,
            error=error,
        )
    return outcome


async def _record_whatsapp(s: AsyncSession, gym_id: uuid.UUID, job: Job, wamid: str) -> None:
    """Show the template in the WhatsApp inbox; receipts then update both rows by wamid."""
    from app.modules.whatsapp.models import WhatsAppConversation, WhatsAppMessage

    assert job.wa_template and job.wa_conversation_id
    name, _, params, body = job.wa_template
    now = utcnow()
    text = render_template(body, params) or name
    s.add(
        WhatsAppMessage(
            gym_id=gym_id,
            conversation_id=job.wa_conversation_id,
            direction="out",
            wamid=wamid,
            type="template",
            body=text,
            template_name=name,
            status="sent",
            sent_at=now,
            status_at=now,
        )
    )
    conv = await s.get(WhatsAppConversation, job.wa_conversation_id)
    if conv is not None:
        conv.last_message_at = now
        conv.last_message_preview = " ".join(text.split())[:120]
