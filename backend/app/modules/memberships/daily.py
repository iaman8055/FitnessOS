"""Daily (run hourly, idempotent) membership maintenance per gym, in the gym's local date:

1. Recompute term states and members' cached status (scheduled→active, →grace, →expired, freezes).
2. Renewal reminders per the gym's reminder rules (in-app, to members with app access), deduped
   per term and offset so re-runs never send twice.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

import structlog
from sqlalchemy import exists, select
from sqlalchemy.orm import aliased

from app.core.dates import local_today
from app.core.resources import Resources
from app.modules.members.models import Member
from app.modules.memberships.models import (
    LIVE_STATES,
    MemberSubscription,
    ReminderRule,
    SubscriptionState,
)
from app.modules.memberships.service import MembershipService
from app.modules.notifications.service import notify
from app.modules.tenants.models import Gym, GymStatus, GymUser

logger = structlog.stdlib.get_logger(__name__)

DEFAULT_REMINDER_OFFSETS = (-7, -3, 0, 3)


@dataclass
class DailySummary:
    gyms: int = 0
    members_refreshed: int = 0
    reminders: int = 0
    errors: list[str] = field(default_factory=list)


async def reminder_offsets(s, gym_id: uuid.UUID) -> list[int]:  # type: ignore[no-untyped-def]
    rules = list(await s.scalars(select(ReminderRule).where(ReminderRule.gym_id == gym_id)))
    if not rules:
        return list(DEFAULT_REMINDER_OFFSETS)
    return sorted(r.offset_days for r in rules if r.enabled)


def _status(offset: int) -> str:
    if offset < 0:
        return f"ends in {-offset} day{'s' if offset != -1 else ''}"
    return "ends today" if offset == 0 else "has ended"


async def run_gym(res: Resources, gym_id: uuid.UUID, timezone: str, summary: DailySummary) -> None:
    svc = MembershipService(res)
    async with res.db.tenant_transaction(gym_id) as s:
        today = local_today(timezone)
        member_ids = set(
            await s.scalars(
                select(MemberSubscription.member_id).where(
                    MemberSubscription.gym_id == gym_id, MemberSubscription.status.in_(LIVE_STATES)
                )
            )
        )
        for member in await s.scalars(
            select(Member).where(Member.gym_id == gym_id, Member.id.in_(member_ids))
        ):
            summary.members_refreshed += 1 if await svc.refresh_member(s, member, today) else 0

        later = aliased(MemberSubscription)
        for offset in await reminder_offsets(s, gym_id):
            end = today - timedelta(days=offset)
            rows = await s.execute(
                select(MemberSubscription, GymUser.user_id)
                .join(
                    Member, (Member.id == MemberSubscription.member_id) & (Member.gym_id == gym_id)
                )
                .join(GymUser, (GymUser.id == Member.gym_user_id) & (GymUser.gym_id == gym_id))
                .where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.end_date == end,
                    MemberSubscription.status.in_(
                        [
                            SubscriptionState.ACTIVE,
                            SubscriptionState.GRACE,
                            SubscriptionState.EXPIRED,
                        ]
                    ),
                    Member.deleted_at.is_(None),
                    GymUser.status == "active",
                    ~exists(
                        select(later.id).where(
                            later.gym_id == gym_id,
                            later.member_id == MemberSubscription.member_id,
                            later.start_date > MemberSubscription.end_date,
                            later.status.in_(LIVE_STATES),
                        )
                    ),
                )
            )
            for sub, user_id in rows.tuples().all():
                if await notify(
                    s,
                    gym_id=gym_id,
                    user_id=user_id,
                    type="membership.renewal_reminder",
                    variables={
                        "plan": sub.plan_name,
                        "status": _status(offset),
                        "end_date": sub.end_date.strftime("%d %b %Y"),
                    },
                    data={
                        "subscription_id": str(sub.id),
                        "end_date": sub.end_date.isoformat(),
                        "href": "/m/profile",
                    },
                    dedupe_key=f"renewal:{sub.id}:{offset}",
                ):
                    summary.reminders += 1


async def run_all(res: Resources) -> DailySummary:
    summary = DailySummary()
    async with res.db.global_transaction() as s:
        gyms = list(
            (await s.execute(select(Gym.id, Gym.timezone).where(Gym.status != GymStatus.CLOSED)))
            .tuples()
            .all()
        )
    for gym_id, tz in gyms:
        try:
            await run_gym(res, gym_id, tz, summary)
            summary.gyms += 1
        except Exception as exc:  # keep going; one gym's bad row must not block the others
            logger.exception("membership_daily_failed", gym_id=str(gym_id))
            summary.errors.append(f"{gym_id}: {type(exc).__name__}")
    return summary
