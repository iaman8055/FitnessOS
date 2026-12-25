"""Platform administration (cross-tenant). Reads that span gyms use ``res.platform_db`` (the
BYPASSRLS role, ADR-003). Writes go through normal tenant transactions so RLS ``WITH CHECK``
still applies and each change is audited inside the affected gym."""

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationFailedError,
)
from app.core.resources import Resources
from app.integrations.email.base import OutgoingEmail
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.auth.models import AuthSession, TokenScope, User
from app.modules.auth.service import AuthService, Target, TokenBundle
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.invitations.service import InvitationService
from app.modules.platform_admin.models import SupportSession
from app.modules.subscriptions.models import OPEN_STATUSES, GymSubscription, SaasPlan
from app.modules.subscriptions.service import GYM_STATUS_FOR, SubscriptionService
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Branch, Gym, GymStatus, GymUser, GymUserKind
from app.modules.tenants.settings import GymSettingsPatch, apply_patch
from app.security.context import AuthzCache, RequestContext
from app.security.permissions import RoleTemplate

_SLUG_CLEAN = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    slug = _SLUG_CLEAN.sub("-", value.lower()).strip("-")
    return slug[:63].rstrip("-") or "gym"


@dataclass(frozen=True, slots=True)
class GymSummary:
    gym: Gym
    owner_name: str | None
    owner_email: str | None
    members: int
    staff: int
    trainers: int
    branches: int
    plan_name: str | None = None
    subscription_status: str | None = None
    plan_started_at: datetime | None = None
    plan_ends_at: datetime | None = None
    online_users: int = 0


# A gym counts as "online" while an owner or staff member has a live session that was used
# recently (access tokens last 15 minutes and are refreshed while the app is open).
ONLINE_WINDOW = timedelta(minutes=20)

# Sortable columns of the gyms list (API value -> SQL expression, chosen in _summary_query).
SORT_KEYS = ("created_at", "name", "status", "owner", "plan", "plan_ends_at", "members", "online")


@dataclass(frozen=True, slots=True)
class GymDetail:
    summary: GymSummary
    branches: list[Branch]
    owners: list[tuple[User, GymUser]]
    pending_owner_invitations: list[Invitation]
    support_sessions: list[tuple[SupportSession, str]]


@dataclass
class Dashboard:
    gyms_total: int = 0
    gyms_by_status: dict[str, int] = field(default_factory=dict)
    gyms_new_30d: int = 0
    users_total: int = 0
    members_active: int = 0
    staff_active: int = 0
    trainers_active: int = 0
    active_support_sessions: int = 0
    signups_by_month: list[tuple[str, int]] = field(default_factory=list)
    recent_gyms: list[Gym] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ActivityRow:
    log: AuditLog
    gym_name: str | None
    actor_name: str | None


class PlatformService:
    def __init__(self, res: Resources) -> None:
        self.res = res
        if not res.platform_db.configured:
            raise ServiceUnavailableError(
                "Platform database access isn't configured (DATABASE_PLATFORM_URL)."
            )

    # --- reads -------------------------------------------------------------------------

    def _summary_query(self) -> Select[Any]:
        counts = (
            select(
                GymUser.gym_id.label("gym_id"),
                func.count().filter(GymUser.kind == GymUserKind.MEMBER).label("members"),
                func.count().filter(GymUser.kind == GymUserKind.STAFF).label("staff"),
                func.count().filter(GymUser.kind == GymUserKind.TRAINER).label("trainers"),
            )
            .where(GymUser.status == "active")
            .group_by(GymUser.gym_id)
            .subquery()
        )
        branches = (
            select(Branch.gym_id.label("gym_id"), func.count().label("branches"))
            .where(Branch.status == "active")
            .group_by(Branch.gym_id)
            .subquery()
        )
        owner = (
            select(User.full_name, User.email)
            .join(GymUser, GymUser.user_id == User.id)
            .where(
                GymUser.gym_id == Gym.id,
                GymUser.kind == GymUserKind.OWNER,
                GymUser.status == "active",
            )
            .order_by(GymUser.created_at)
            .limit(1)
            .lateral()
        )
        subscription = (
            select(
                GymSubscription.gym_id.label("gym_id"),
                SaasPlan.name.label("plan_name"),
                GymSubscription.status.label("status"),
                GymSubscription.created_at.label("started_at"),
                func.coalesce(
                    GymSubscription.current_period_end, GymSubscription.trial_ends_at
                ).label("ends_at"),
            )
            .join(SaasPlan, SaasPlan.id == GymSubscription.plan_id)
            .where(GymSubscription.status.in_(OPEN_STATUSES))
            .subquery()
        )
        now = utcnow()
        online = (
            select(
                AuthSession.gym_id.label("gym_id"),
                func.count(func.distinct(AuthSession.user_id)).label("users"),
            )
            .join(GymUser, GymUser.id == AuthSession.gym_user_id)
            .where(
                AuthSession.revoked_at.is_(None),
                AuthSession.support_session_id.is_(None),
                AuthSession.expires_at > now,
                AuthSession.last_used_at > now - ONLINE_WINDOW,
                GymUser.kind.in_((GymUserKind.OWNER, GymUserKind.STAFF)),
            )
            .group_by(AuthSession.gym_id)
            .subquery()
        )
        self._sort_columns = {
            "created_at": Gym.created_at,
            "name": func.lower(Gym.name),
            "status": Gym.status,
            "owner": func.lower(owner.c.full_name),
            "plan": func.lower(subscription.c.plan_name),
            "plan_ends_at": subscription.c.ends_at,
            "members": func.coalesce(counts.c.members, 0),
            "online": func.coalesce(online.c.users, 0),
        }
        return (
            select(
                Gym,
                owner.c.full_name,
                owner.c.email,
                func.coalesce(counts.c.members, 0),
                func.coalesce(counts.c.staff, 0),
                func.coalesce(counts.c.trainers, 0),
                func.coalesce(branches.c.branches, 0),
                subscription.c.plan_name,
                subscription.c.status,
                subscription.c.started_at,
                subscription.c.ends_at,
                func.coalesce(online.c.users, 0),
            )
            # Explicit left side: SQLAlchemy 2.1 won't guess it next to the LATERAL subquery.
            .select_from(Gym)
            .outerjoin(owner, true())
            .outerjoin(counts, counts.c.gym_id == Gym.id)
            .outerjoin(branches, branches.c.gym_id == Gym.id)
            .outerjoin(subscription, subscription.c.gym_id == Gym.id)
            .outerjoin(online, online.c.gym_id == Gym.id)
        )

    @staticmethod
    def _to_summary(row: Any) -> GymSummary:
        (gym, owner_name, owner_email, members, staff, trainers, branch_count, plan, sub) = row[:9]
        started, ends, online = row[9:12]
        return GymSummary(
            gym,
            owner_name,
            owner_email,
            members,
            staff,
            trainers,
            branch_count,
            plan,
            sub,
            plan_started_at=started,
            plan_ends_at=ends,
            online_users=int(online or 0),
        )

    async def list_gyms(
        self,
        *,
        q: str | None,
        status: str | None,
        page: int,
        page_size: int,
        sort: str = "created_at",
        order: str = "desc",
    ) -> tuple[list[GymSummary], int]:
        query = self._summary_query()
        filters = []
        if status:
            filters.append(Gym.status == status)
        if q:
            like = f"%{q.lower()}%"
            filters.append(
                or_(
                    func.lower(Gym.name).like(like),
                    Gym.slug.like(like),
                    Gym.contact_email.ilike(like),
                )
            )
        if filters:
            query = query.where(and_(*filters))
        async with self.res.platform_db.global_transaction() as s:
            total = await s.scalar(select(func.count()).select_from(Gym).where(*filters))
            rows = await s.execute(
                query.order_by(*self._order_by(sort, order))
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
            return [self._to_summary(r) for r in rows.all()], int(total or 0)

    def _order_by(self, sort: str, order: str) -> list[Any]:
        column = self._sort_columns.get(sort, Gym.created_at)
        primary = column.desc().nulls_last() if order == "desc" else column.asc().nulls_last()
        return [primary, Gym.created_at.desc()]  # stable tie-break

    async def get_gym(self, gym_id: uuid.UUID) -> GymDetail:
        async with self.res.platform_db.global_transaction() as s:
            row = (await s.execute(self._summary_query().where(Gym.id == gym_id))).one_or_none()
            if row is None:
                raise NotFoundError("Gym not found")
            branches = list(
                await s.scalars(
                    select(Branch)
                    .where(Branch.gym_id == gym_id)
                    .order_by(Branch.status, Branch.name)
                )
            )
            owners = list(
                (
                    await s.execute(
                        select(User, GymUser)
                        .join(GymUser, GymUser.user_id == User.id)
                        .where(GymUser.gym_id == gym_id, GymUser.kind == GymUserKind.OWNER)
                        .order_by(GymUser.created_at)
                    )
                )
                .tuples()
                .all()
            )
            invites = list(
                await s.scalars(
                    select(Invitation)
                    .where(
                        Invitation.gym_id == gym_id,
                        Invitation.kind == GymUserKind.OWNER,
                        Invitation.status == InvitationStatus.PENDING,
                    )
                    .order_by(Invitation.created_at.desc())
                )
            )
            supports = list(
                (
                    await s.execute(
                        select(SupportSession, User.full_name)
                        .join(User, User.id == SupportSession.admin_user_id)
                        .where(SupportSession.gym_id == gym_id)
                        .order_by(SupportSession.created_at.desc())
                        .limit(10)
                    )
                )
                .tuples()
                .all()
            )
        return GymDetail(self._to_summary(row), branches, owners, invites, supports)

    async def dashboard(self) -> Dashboard:
        now = utcnow()
        d = Dashboard()
        async with self.res.platform_db.global_transaction() as s:
            for status, count in (
                (await s.execute(select(Gym.status, func.count()).group_by(Gym.status)))
                .tuples()
                .all()
            ):
                d.gyms_by_status[status] = count
            d.gyms_total = sum(d.gyms_by_status.values())
            d.gyms_new_30d = int(
                await s.scalar(
                    select(func.count()).where(Gym.created_at >= now - timedelta(days=30))
                )
                or 0
            )
            d.users_total = int(await s.scalar(select(func.count()).select_from(User)) or 0)
            for kind, count in (
                (
                    await s.execute(
                        select(GymUser.kind, func.count())
                        .where(GymUser.status == "active")
                        .group_by(GymUser.kind)
                    )
                )
                .tuples()
                .all()
            ):
                if kind == GymUserKind.MEMBER:
                    d.members_active = count
                elif kind == GymUserKind.TRAINER:
                    d.trainers_active = count
                else:
                    d.staff_active += count
            d.active_support_sessions = int(
                await s.scalar(
                    select(func.count()).where(
                        SupportSession.ended_at.is_(None), SupportSession.expires_at > now
                    )
                )
                or 0
            )
            month = func.to_char(func.date_trunc("month", Gym.created_at), "YYYY-MM")
            since = (now.replace(day=1) - timedelta(days=150)).replace(day=1)
            monthly: dict[str, int] = dict(
                (
                    await s.execute(
                        select(month, func.count()).where(Gym.created_at >= since).group_by(month)
                    )
                )
                .tuples()
                .all()
            )
            cursor = since
            for _ in range(6):
                key = cursor.strftime("%Y-%m")
                d.signups_by_month.append((key, int(monthly.get(key, 0))))
                cursor = (cursor + timedelta(days=32)).replace(day=1)
            d.recent_gyms = list(
                await s.scalars(select(Gym).order_by(Gym.created_at.desc()).limit(5))
            )
        return d

    async def activity(
        self, *, gym_id: uuid.UUID | None, page: int, page_size: int, platform_only: bool
    ) -> tuple[list[ActivityRow], int]:
        filters = []
        if gym_id:
            filters.append(AuditLog.gym_id == gym_id)
        if platform_only:
            filters.append(AuditLog.action.like("platform.%"))
        async with self.res.platform_db.global_transaction() as s:
            total = await s.scalar(select(func.count()).select_from(AuditLog).where(*filters))
            rows = await s.execute(
                select(AuditLog, Gym.name, User.full_name)
                .outerjoin(Gym, Gym.id == AuditLog.gym_id)
                .outerjoin(User, User.id == AuditLog.actor_user_id)
                .where(*filters)
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
            return [ActivityRow(log, g, a) for log, g, a in rows.tuples().all()], int(total or 0)

    # --- writes ------------------------------------------------------------------------

    async def onboard_gym(
        self,
        ctx: RequestContext,
        *,
        name: str,
        slug: str | None,
        timezone: str,
        country: str,
        currency: str,
        legal_name: str | None,
        contact_email: str | None,
        contact_phone: str | None,
        owner_name: str,
        owner_email: str,
        contact_name: str | None = None,
        owner_phone: str | None = None,
        plan_id: uuid.UUID | None = None,
        price_id: uuid.UUID | None = None,
        start_trial: bool = True,
    ) -> tuple[Gym, Invitation, OutgoingEmail]:
        final_slug = slug or slugify(name)
        holder: dict[str, Any] = {}

        async def hook(s: AsyncSession, gym: Gym) -> None:
            gym.contact_name = contact_name
            role = await tenants.system_role(s, gym.id, RoleTemplate.OWNER)
            assert role is not None
            inv, mail = await InvitationService(self.res).issue_in_session(
                s,
                gym,
                email=owner_email,
                full_name=owner_name,
                phone=owner_phone,
                kind=GymUserKind.OWNER,
                role=role,
                invited_by=ctx.user_id,
                ip=ctx.ip,
            )
            holder["inv"], holder["mail"] = inv, mail
            if plan_id is not None:
                await SubscriptionService(self.res).assign_plan(
                    actor=ctx.user_id,
                    gym_id=gym.id,
                    plan_id=plan_id,
                    price_id=price_id,
                    start_trial=start_trial,
                    session=s,
                )
            await audit.record(
                s,
                "platform.gym_created",
                gym_id=gym.id,
                actor_user_id=ctx.user_id,
                entity_type="gym",
                entity_id=gym.id,
                changes={"name": name, "slug": final_slug, "owner_invited": True},
                ip=ctx.ip,
            )

        gym = await tenants.create_gym(
            self.res.db,
            name=name,
            slug=final_slug,
            timezone=timezone,
            country=country,
            currency=currency,
            legal_name=legal_name,
            contact_email=contact_email,
            contact_phone=contact_phone,
            created_by=ctx.user_id,
            session_hook=hook,
        )
        return gym, holder["inv"], holder["mail"]

    async def update_gym(
        self, ctx: RequestContext, gym_id: uuid.UUID, changes: dict[str, Any]
    ) -> None:
        settings_patch: GymSettingsPatch | None = changes.pop("settings", None)
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get(Gym, gym_id, with_for_update=True)
            if gym is None:
                raise NotFoundError("Gym not found")
            if "slug" in changes and changes["slug"] != gym.slug:
                taken = await s.scalar(select(Gym.id).where(Gym.slug == changes["slug"]))
                if taken:
                    raise ValidationFailedError(
                        "This web address is taken. Choose another.", field="slug", code="DUPLICATE"
                    )
            for key, value in changes.items():
                setattr(gym, key, value)
            if settings_patch is not None:
                gym.settings = apply_patch(gym.settings, settings_patch)
            logged = {k: str(v) if v is not None else None for k, v in changes.items()}
            if settings_patch is not None:
                logged["settings"] = str(settings_patch.model_dump(exclude_none=True))
            await audit.record(
                s,
                "platform.gym_updated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="gym",
                entity_id=gym_id,
                changes=logged,
                ip=ctx.ip,
            )

    async def set_status(
        self, ctx: RequestContext, gym_id: uuid.UUID, *, suspend: bool, reason: str
    ) -> None:
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get(Gym, gym_id, with_for_update=True)
            if gym is None:
                raise NotFoundError("Gym not found")
            if suspend:
                if gym.status in (GymStatus.SUSPENDED, GymStatus.CLOSED):
                    raise ConflictError(
                        f"The gym is already {gym.status}", code="INVALID_STATE_TRANSITION"
                    )
                new_status = GymStatus.SUSPENDED
            else:
                if gym.status != GymStatus.SUSPENDED:
                    raise ConflictError(
                        "Only suspended gyms can be reactivated", code="INVALID_STATE_TRANSITION"
                    )
                # Back to whatever the SaaS subscription says (legacy gyms without one: active).
                sub_status = await s.scalar(
                    select(GymSubscription.status).where(
                        GymSubscription.gym_id == gym_id, GymSubscription.status.in_(OPEN_STATUSES)
                    )
                )
                if sub_status is not None:
                    new_status = GYM_STATUS_FOR[sub_status]
                elif await s.scalar(
                    select(GymSubscription.id).where(GymSubscription.gym_id == gym_id).limit(1)
                ):
                    new_status = GymStatus.EXPIRED
                else:
                    new_status = GymStatus.ACTIVE
            previous = gym.status
            gym.status, gym.status_reason, gym.status_changed_at = new_status, reason, now
            await audit.record(
                s,
                "platform.gym_suspended" if suspend else "platform.gym_reactivated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="gym",
                entity_id=gym_id,
                changes={"from": previous, "to": new_status.value, "reason": reason},
                ip=ctx.ip,
            )
        # Every cached context for the gym is now stale → enforcement is immediate.
        await AuthzCache(self.res).bump_gym(gym_id)

    async def slug_taken(self, slug: str, *, exclude_gym_id: uuid.UUID | None = None) -> bool:
        async with self.res.platform_db.global_transaction() as s:
            query = select(Gym.id).where(Gym.slug == slug)
            if exclude_gym_id is not None:
                query = query.where(Gym.id != exclude_gym_id)
            return (await s.scalar(query)) is not None

    async def invite_owner(
        self,
        ctx: RequestContext,
        gym_id: uuid.UUID,
        *,
        email: str,
        full_name: str,
        phone: str | None = None,
    ) -> tuple[Invitation, OutgoingEmail]:
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get(Gym, gym_id)
            if gym is None:
                raise NotFoundError("Gym not found")
            already = await s.scalar(
                select(GymUser.id)
                .join(User, User.id == GymUser.user_id)
                .where(
                    GymUser.gym_id == gym_id,
                    User.email == email,
                    GymUser.kind == GymUserKind.OWNER,
                    GymUser.status == "active",
                )
            )
            if already:
                raise ConflictError("This person is already an owner", code="DUPLICATE")
            role = await tenants.system_role(s, gym_id, RoleTemplate.OWNER)
            assert role is not None
            inv, mail = await InvitationService(self.res).issue_in_session(
                s,
                gym,
                email=email,
                full_name=full_name,
                phone=phone,
                kind=GymUserKind.OWNER,
                role=role,
                invited_by=ctx.user_id,
                ip=ctx.ip,
            )
            await audit.record(
                s,
                "platform.owner_invited",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="invitation",
                entity_id=inv.id,
                ip=ctx.ip,
            )
        return inv, mail

    async def resend_owner_invitation(
        self,
        ctx: RequestContext,
        gym_id: uuid.UUID,
        invitation_id: uuid.UUID,
        *,
        email: str | None = None,
    ) -> tuple[Invitation, OutgoingEmail]:
        """Send the owner invitation again with a fresh link, to the registered owner (same name
        and phone), optionally at a corrected email. The previous link stops working."""
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get(Gym, gym_id)
            old = await s.get(Invitation, invitation_id, with_for_update=True)
            if gym is None or old is None or old.gym_id != gym_id or old.kind != GymUserKind.OWNER:
                raise NotFoundError("Invitation not found")
            if old.status == InvitationStatus.ACCEPTED:
                raise ConflictError(
                    "The owner has already accepted this invitation", code="ALREADY_ACCEPTED"
                )
            target = (email or old.email).lower()
            if old.status == InvitationStatus.PENDING:
                old.status, old.revoked_at = InvitationStatus.REVOKED, utcnow()
                await s.flush()
            role = await tenants.system_role(s, gym_id, RoleTemplate.OWNER)
            assert role is not None
            inv, mail = await InvitationService(self.res).issue_in_session(
                s,
                gym,
                email=target,
                full_name=old.full_name,
                phone=old.phone,
                kind=GymUserKind.OWNER,
                role=role,
                invited_by=ctx.user_id,
                ip=ctx.ip,
            )
            await audit.record(
                s,
                "platform.owner_invitation_resent",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="invitation",
                entity_id=inv.id,
                changes={"email_changed": target != old.email.lower()},
                ip=ctx.ip,
            )
        return inv, mail

    async def start_support(
        self, ctx: RequestContext, gym_id: uuid.UUID, *, reason: str, mode: str, minutes: int
    ) -> TokenBundle:
        limit = self.res.settings.support_session_max_minutes
        if minutes > limit:
            raise ValidationFailedError(
                f"Support sessions last at most {limit} minutes", field="minutes"
            )
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get(Gym, gym_id)
            if gym is None:
                raise NotFoundError("Gym not found")
            # One open support session per admin: end any other before starting a new one.
            others = await s.scalars(
                select(SupportSession).where(
                    SupportSession.admin_user_id == ctx.user_id, SupportSession.ended_at.is_(None)
                )
            )
            for other in others:
                other.ended_at, other.end_reason = now, "superseded"
            support = SupportSession(
                admin_user_id=ctx.user_id,
                gym_id=gym_id,
                reason=reason,
                mode=mode,
                expires_at=now + timedelta(minutes=minutes),
            )
            s.add(support)
            await s.flush()
            await audit.record(
                s,
                "platform.support_started",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="support_session",
                entity_id=support.id,
                changes={"mode": mode, "minutes": minutes, "reason": reason},
                ip=ctx.ip,
            )
        target = Target(TokenScope.TENANT, gym_id, kind="support", support_session_id=support.id)
        return await AuthService(self.res).retarget_session(
            ctx, target, "auth.support_session_entered", {"support_session_id": str(support.id)}
        )
