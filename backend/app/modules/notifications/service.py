"""Notification entry point and settings (Phase 15, ADR-039).

``notify()`` runs inside the producer's transaction: it renders the in-app row (gym override or
catalog default), then queues one ``notification_deliveries`` row per external channel the
recipient wants and the gym allows. Nothing leaves the process here; the dispatcher sends after
commit, so a rolled-back producer never notifies anyone.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.ids import new_id
from app.modules.auth.models import User
from app.modules.members.models import Member
from app.modules.notifications.catalog import (
    EXTERNAL,
    TYPES,
    Channel,
    default_enabled,
)
from app.modules.notifications.models import (
    MessageTemplate,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    PushSubscription,
)
from app.modules.notifications.render import render
from app.modules.tenants.models import Gym, GymUser, GymUserStatus


def first_name(full_name: str | None) -> str:
    return (full_name or "").split(" ")[0] or "there"


def money_text(minor: int, currency: str) -> str:
    symbol = {"INR": "₹"}.get(currency, f"{currency} ")
    whole, frac = divmod(minor, 100)
    return f"{symbol}{whole:,}" + (f".{frac:02d}" if frac else "")


def local_text(at: datetime, timezone: str) -> str:
    from zoneinfo import ZoneInfo

    return at.astimezone(ZoneInfo(timezone)).strftime("%a %d %b, %I:%M %p")


async def gym_templates(
    s: AsyncSession, gym_id: uuid.UUID, type_: str
) -> dict[str, MessageTemplate]:
    return {
        t.channel: t
        for t in await s.scalars(
            select(MessageTemplate).where(
                MessageTemplate.gym_id == gym_id, MessageTemplate.type == type_
            )
        )
    }


async def notify(
    s: AsyncSession,
    *,
    gym_id: uuid.UUID,
    user_id: uuid.UUID,
    type: str,
    variables: Mapping[str, object] | None = None,
    data: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> bool:
    """Create the in-app notification and queue external deliveries. Returns False when
    ``dedupe_key`` was already used (re-runs of scheduled jobs are safe)."""
    spec = TYPES[type]
    gym = await s.get_one(Gym, gym_id)
    user_row = (
        await s.execute(select(User.full_name, User.email).where(User.id == user_id))
    ).first()
    if user_row is None:
        return False
    full_name, email = user_row
    values: dict[str, object] = {"gym_name": gym.name, "first_name": first_name(full_name)}
    values.update(variables or {})
    templates = await gym_templates(s, gym_id, type)
    in_app = templates.get("in_app")
    title = render((in_app.subject if in_app and in_app.subject else spec.title), values)
    body = render((in_app.body if in_app and in_app.body else spec.body), values)

    nid = await s.scalar(
        insert(Notification)
        .values(
            id=new_id(),
            gym_id=gym_id,
            user_id=user_id,
            type=type,
            title=title[:160],
            body=body,
            data={**(data or {}), "vars": {k: str(v) for k, v in values.items()}},
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=["gym_id", "dedupe_key"])
        .returning(Notification.id)
    )
    if nid is None:
        return False

    prefs = {
        p.channel: p.enabled
        for p in await s.scalars(
            select(NotificationPreference).where(
                NotificationPreference.gym_id == gym_id,
                NotificationPreference.user_id == user_id,
                NotificationPreference.type == type,
            )
        )
    }
    now = utcnow()
    for channel in EXTERNAL:
        if not prefs.get(channel, default_enabled(spec, channel)):
            continue
        tpl = templates.get(channel)
        if tpl is not None and not tpl.enabled:
            continue
        if channel == "email" and not email:
            continue
        if channel == "whatsapp" and (tpl is None or not tpl.wa_template_name):
            continue  # needs a gym-mapped approved template
        if channel == "push" and not await s.scalar(
            select(
                exists().where(
                    PushSubscription.gym_id == gym_id, PushSubscription.user_id == user_id
                )
            )
        ):
            continue
        s.add(
            NotificationDelivery(
                gym_id=gym_id,
                notification_id=nid,
                channel=channel,
                status="queued",
                next_attempt_at=now,
            )
        )
    return True


async def member_user(s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID) -> uuid.UUID | None:
    """The member's app login, if they have one and it's active."""
    user_id: uuid.UUID | None = await s.scalar(
        select(GymUser.user_id)
        .join(Member, (Member.gym_user_id == GymUser.id) & (Member.gym_id == GymUser.gym_id))
        .where(
            Member.gym_id == gym_id,
            Member.id == member_id,
            Member.deleted_at.is_(None),
            GymUser.status == GymUserStatus.ACTIVE,
        )
    )
    return user_id


async def staff_user(
    s: AsyncSession, gym_id: uuid.UUID, gym_user_id: uuid.UUID | None
) -> uuid.UUID | None:
    if gym_user_id is None:
        return None
    user_id: uuid.UUID | None = await s.scalar(
        select(GymUser.user_id).where(
            GymUser.gym_id == gym_id,
            GymUser.id == gym_user_id,
            GymUser.status == GymUserStatus.ACTIVE,
        )
    )
    return user_id


async def notify_member(
    s: AsyncSession,
    *,
    gym_id: uuid.UUID,
    member_id: uuid.UUID,
    type: str,
    variables: Mapping[str, object] | None = None,
    data: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> bool:
    user_id = await member_user(s, gym_id, member_id)
    if user_id is None:
        return False  # no app access: staff reach them by phone/WhatsApp from the CRM
    return await notify(
        s,
        gym_id=gym_id,
        user_id=user_id,
        type=type,
        variables=variables,
        data=data,
        dedupe_key=dedupe_key,
    )


# --- inbox ------------------------------------------------------------------------------------


async def list_for_user(
    s: AsyncSession, gym_id: uuid.UUID, user_id: uuid.UUID, *, limit: int
) -> tuple[list[Notification], int]:
    rows = list(
        await s.scalars(
            select(Notification)
            .where(Notification.gym_id == gym_id, Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    )
    unread = await s.scalar(
        select(func.count()).where(
            Notification.gym_id == gym_id,
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
    )
    return rows, int(unread or 0)


async def mark_read(
    s: AsyncSession, gym_id: uuid.UUID, user_id: uuid.UUID, notification_id: uuid.UUID | None
) -> int:
    stmt = update(Notification).where(
        Notification.gym_id == gym_id,
        Notification.user_id == user_id,
        Notification.read_at.is_(None),
    )
    if notification_id is not None:
        stmt = stmt.where(Notification.id == notification_id)
    result = await s.execute(stmt.values(read_at=utcnow()))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def channel_default(type_: str, channel: Channel) -> bool:
    return default_enabled(TYPES[type_], channel)
