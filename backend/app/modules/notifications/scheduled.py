"""Time-driven notifications (Phase 15, ADR-039), run every minute by Celery beat.

* Important notices: when an ``important`` notice goes live (``publish_at`` reached), notify every
  member with an app login in the notice's branches. Notices published over a day ago are never
  announced late.
* Enquiry follow-ups: five minutes before ``due_at``, notify the assigned staff member.

``notified_at`` marks each row as handled and the per-row dedupe key makes a re-run harmless.
"""

import uuid
from datetime import timedelta

import structlog
from sqlalchemy import or_, select

from app.core.clock import utcnow
from app.core.resources import Resources
from app.modules.community.models import Notice
from app.modules.leads.models import OPEN_STATUSES, Lead, LeadFollowup
from app.modules.members.models import Member
from app.modules.notifications.service import local_text, notify, staff_user
from app.modules.tenants.models import Gym, GymStatus, GymUser, GymUserStatus

logger = structlog.stdlib.get_logger(__name__)

LOOKBACK = timedelta(days=1)
FOLLOWUP_LEAD = timedelta(minutes=5)
NOTICE_BATCH = 20
FOLLOWUP_BATCH = 200


def _excerpt(text: str, limit: int = 200) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


async def run_all(res: Resources) -> dict[str, int]:
    totals = {"gyms": 0, "notices": 0, "notice_recipients": 0, "followups": 0}
    async with res.db.global_transaction() as s:
        gyms = list(
            (await s.execute(select(Gym.id, Gym.timezone).where(Gym.status != GymStatus.CLOSED)))
            .tuples()
            .all()
        )
    for gym_id, tz in gyms:
        try:
            n, r = await _notices(res, gym_id)
            f = await _followups(res, gym_id, tz)
            totals["notices"] += n
            totals["notice_recipients"] += r
            totals["followups"] += f
            totals["gyms"] += 1
        except Exception:
            logger.exception("scheduled_notifications_failed", gym_id=str(gym_id))
    return totals


async def _notices(res: Resources, gym_id: uuid.UUID) -> tuple[int, int]:
    now = utcnow()
    notices, recipients = 0, 0
    async with res.db.tenant_transaction(gym_id) as s:
        due = list(
            await s.scalars(
                select(Notice)
                .where(
                    Notice.gym_id == gym_id,
                    Notice.status == "published",
                    Notice.priority == "important",
                    Notice.notified_at.is_(None),
                    Notice.publish_at <= now,
                    Notice.publish_at >= now - LOOKBACK,
                    or_(Notice.expires_at.is_(None), Notice.expires_at > now),
                )
                .order_by(Notice.publish_at)
                .limit(NOTICE_BATCH)
                .with_for_update(skip_locked=True)
            )
        )
        for notice in due:
            q = (
                select(GymUser.user_id)
                .join(
                    Member, (Member.gym_user_id == GymUser.id) & (Member.gym_id == GymUser.gym_id)
                )
                .where(
                    Member.gym_id == gym_id,
                    Member.deleted_at.is_(None),
                    GymUser.status == GymUserStatus.ACTIVE,
                )
            )
            if notice.branch_ids:
                q = q.where(
                    or_(
                        Member.home_branch_id.is_(None),
                        Member.home_branch_id.in_(list(notice.branch_ids)),
                    )
                )
            variables = {"notice_title": notice.title, "excerpt": _excerpt(notice.body)}
            for user_id in set(await s.scalars(q)):
                if await notify(
                    s,
                    gym_id=gym_id,
                    user_id=user_id,
                    type="notice.important",
                    variables=variables,
                    data={"notice_id": str(notice.id), "href": "/m/community"},
                    dedupe_key=f"notice:{notice.id}:{user_id}",
                ):
                    recipients += 1
            notice.notified_at = now
            notices += 1
    return notices, recipients


async def _followups(res: Resources, gym_id: uuid.UUID, timezone: str) -> int:
    now = utcnow()
    sent = 0
    async with res.db.tenant_transaction(gym_id) as s:
        rows = list(
            (
                await s.execute(
                    select(LeadFollowup, Lead.name)
                    .join(Lead, (Lead.id == LeadFollowup.lead_id) & (Lead.gym_id == gym_id))
                    .where(
                        LeadFollowup.gym_id == gym_id,
                        LeadFollowup.notified_at.is_(None),
                        LeadFollowup.done_at.is_(None),
                        LeadFollowup.cancelled_at.is_(None),
                        LeadFollowup.due_at <= now + FOLLOWUP_LEAD,
                        LeadFollowup.due_at >= now - LOOKBACK,
                        Lead.status.in_(OPEN_STATUSES),
                    )
                    .order_by(LeadFollowup.due_at)
                    .limit(FOLLOWUP_BATCH)
                    .with_for_update(of=LeadFollowup, skip_locked=True)
                )
            )
            .tuples()
            .all()
        )
        for f, lead_name in rows:
            f.notified_at = now
            user_id = await staff_user(s, gym_id, f.assigned_to)
            if user_id is None:
                continue
            if await notify(
                s,
                gym_id=gym_id,
                user_id=user_id,
                type="lead.followup_due",
                variables={
                    "lead_name": lead_name,
                    "channel": f.channel.replace("_", " ").capitalize(),
                    "due_time": local_text(f.due_at, timezone),
                    "note": f" {f.note}" if f.note else "",
                },
                data={
                    "lead_id": str(f.lead_id),
                    "followup_id": str(f.id),
                    "href": f"/gym/leads/{f.lead_id}",
                },
                dedupe_key=f"followup:{f.id}",
            ):
                sent += 1
    return sent
