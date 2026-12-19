"""Gym dashboard (Phase 5). Every number comes from this gym's own rows (tenant transaction +
explicit gym filter). Widgets whose data source arrives in a later phase are returned as
``unavailable`` with the phase, never as zeros or sample data (master prompt §23-24)."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import cast, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.resources import Resources
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.members.models import Member
from app.modules.payments.reports import memberships_report, payments_report
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import compute
from app.modules.subscriptions.models import GymSubscription, SaasPlan
from app.modules.subscriptions.overview import usage
from app.modules.tenants.models import Branch, Gym, GymUser, GymUserKind
from app.security.context import RequestContext


@dataclass
class Dashboard:
    gym_name: str
    timezone: str
    counts: dict[str, int] = field(default_factory=dict)
    plan: dict[str, Any] | None = None
    limits: list[dict[str, Any]] = field(default_factory=list)
    setup: list[dict[str, Any]] = field(default_factory=list)
    recent_activity: list[dict[str, Any]] | None = None
    members: dict[str, int] = field(default_factory=dict)
    revenue: dict[str, Any] | None = None
    upcoming: list[dict[str, Any]] = field(default_factory=list)


# Widgets planned for the dashboard, with the phase that provides their data.
# Widgets announced for later phases (empty since Phase 14 delivered enquiries).
UPCOMING: list[dict[str, Any]] = []


async def build_dashboard(res: Resources, ctx: RequestContext) -> Dashboard:
    gym_id = ctx.tenant_id
    now = utcnow()
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get_one(Gym, gym_id)
        d = Dashboard(gym_name=gym.name, timezone=gym.timezone)

        kinds = dict(
            (
                await s.execute(
                    select(GymUser.kind, func.count())
                    .where(GymUser.gym_id == gym_id, GymUser.status == "active")
                    .group_by(GymUser.kind)
                )
            )
            .tuples()
            .all()
        )
        d.counts = {
            "members_with_app": int(kinds.get(GymUserKind.MEMBER, 0)),
            "owners": int(kinds.get(GymUserKind.OWNER, 0)),
            "staff": int(kinds.get(GymUserKind.STAFF, 0)),
            "trainers": int(kinds.get(GymUserKind.TRAINER, 0)),
            "branches": int(
                await s.scalar(
                    select(func.count()).where(Branch.gym_id == gym_id, Branch.status == "active")
                )
                or 0
            ),
            "pending_invitations": int(
                await s.scalar(
                    select(func.count()).where(
                        Invitation.gym_id == gym_id,
                        Invitation.status == InvitationStatus.PENDING,
                        Invitation.expires_at > now,
                    )
                )
                or 0
            ),
            "joined_last_30_days": int(
                await s.scalar(
                    select(func.count()).where(
                        GymUser.gym_id == gym_id,
                        GymUser.status == "active",
                        GymUser.created_at >= now - timedelta(days=30),
                    )
                )
                or 0
            ),
        }

        sub = (
            await s.execute(
                select(GymSubscription, SaasPlan.name)
                .join(SaasPlan, SaasPlan.id == GymSubscription.plan_id)
                .where(GymSubscription.gym_id == gym_id)
                .order_by(GymSubscription.created_at.desc())
                .limit(1)
            )
        ).one_or_none()
        if sub is not None:
            subscription, plan_name = sub.tuple()
            d.plan = {
                "name": plan_name,
                "status": subscription.status,
                "trial_ends_at": subscription.trial_ends_at,
                "current_period_end": subscription.current_period_end,
            }
        ents = await compute(s, gym_id, now)
        used = await usage(s, gym_id)
        for key in (F.MEMBERS_MAX, F.STAFF_MAX, F.BRANCHES_MAX):
            d.limits.append(
                {"key": key.value, "used": used.get(key.value, 0), "limit": ents.limit(key.value)}
            )

        branches_described = int(
            await s.scalar(
                select(func.count()).where(
                    Branch.gym_id == gym_id,
                    Branch.status == "active",
                    Branch.address_line1.is_not(None),
                    Branch.opening_hours != cast(literal("{}"), JSONB),
                )
            )
            or 0
        )
        staff_total = d.counts["staff"] + d.counts["trainers"]
        d.setup = [
            {
                "key": "logo",
                "title": "Upload your logo",
                "done": gym.logo_file_id is not None,
                "href": "/gym/settings",
            },
            {
                "key": "contact",
                "title": "Add contact details",
                "done": bool(gym.contact_email or gym.contact_phone),
                "href": "/gym/settings",
            },
            {
                "key": "branches",
                "title": "Add branch address and opening hours",
                "done": branches_described > 0,
                "href": "/gym/settings",
            },
            {
                "key": "team",
                "title": "Invite your staff and trainers",
                "done": staff_total > 0 or d.counts["pending_invitations"] > 0,
                "href": "/gym/staff",
            },
            {"key": "plan", "title": "Choose a plan", "done": sub is not None, "href": "/gym/plan"},
        ]

        if ctx.has("audit.read") and ents.enabled(F.AUDIT_LOG.value):
            rows = await s.execute(
                select(AuditLog.id, AuditLog.action, AuditLog.created_at, User.full_name)
                .outerjoin(User, User.id == AuditLog.actor_user_id)
                .where(AuditLog.gym_id == gym_id)
                .order_by(AuditLog.created_at.desc())
                .limit(8)
            )
            d.recent_activity = [
                {"id": i, "action": a, "created_at": c, "actor_name": n}
                for i, a, c, n in rows.tuples().all()
            ]

    d.upcoming = [dict(w, status="unavailable") for w in UPCOMING]

    today = local_today(d.timezone)
    if ctx.has("members.read"):
        m = await memberships_report(res, gym_id, today.replace(day=1), today)
        async with res.db.tenant_transaction(gym_id) as s:
            statuses = dict(
                (
                    await s.execute(
                        select(Member.status, func.count())
                        .where(Member.gym_id == gym_id, Member.deleted_at.is_(None))
                        .group_by(Member.status)
                    )
                )
                .tuples()
                .all()
            )
        d.members = {
            "total": int(sum(statuses.values())),
            "active": int(statuses.get("active", 0)),
            "frozen": int(statuses.get("frozen", 0)),
            "grace": int(statuses.get("grace", 0)),
            "expired": int(statuses.get("expired", 0)),
            "without_membership": int(statuses.get("none", 0)),
            "expiring_7_days": m.expiring_7_days,
            "sold_this_month": m.sold,
            "renewals_this_month": m.renewals,
        }
        if ctx.has("payments.read"):
            month = await payments_report(res, gym_id, today.replace(day=1), today)
            day = month.by_day[-1][1] if month.by_day else 0
            d.revenue = {
                "currency": month.currency,
                "today_minor": day,
                "month_minor": month.collected_minor,
                "outstanding_minor": m.outstanding_minor,
            }
    return d
