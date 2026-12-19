"""Member records. Every query is filtered by the token's gym (and the caller's branch scope,
when set) on top of RLS; members from another gym or branch are simply not found."""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.integrations.email.base import OutgoingEmail
from app.modules.audit import service as audit
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.members.models import Member, MemberNote, MemberStatus
from app.modules.memberships.models import (
    LIVE_STATES,
    MembershipFreeze,
    MemberSubscription,
    SubscriptionState,
)
from app.modules.memberships.service import paid_by_subscription
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.payments.sequences import next_value
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import (
    Entitlements,
    EntitlementService,
    enforce_limit,
)
from app.modules.subscriptions.overview import usage_query
from app.modules.tenants.models import Branch, Gym, GymUser, GymUserKind
from app.security.context import RequestContext


@dataclass
class TermView:
    sub: MemberSubscription
    paid_minor: int
    freezes: list[MembershipFreeze] = field(default_factory=list)

    @property
    def balance_minor(self) -> int:
        return self.sub.amount_due_minor - self.paid_minor


@dataclass
class MemberListRow:
    member: Member
    branch_name: str | None
    current: MemberSubscription | None
    balance_minor: int
    has_app: bool


@dataclass
class MemberDetail:
    member: Member
    branch_name: str | None
    terms: list[TermView]
    payments: list[tuple[Payment, list[PaymentAllocation]]]
    notes: list[tuple[MemberNote, str | None]]
    app_status: str  # none | invited | active | disabled
    today: date
    trainers: list[Any] = field(default_factory=list)


def scoped(q: Select[Any], ctx: RequestContext) -> Select[Any]:
    q = q.where(Member.gym_id == ctx.tenant_id, Member.deleted_at.is_(None))
    if ctx.branch_scope is not None:
        q = q.where(
            or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope))
        )
    return q


def current_term(subs: list[MemberSubscription]) -> MemberSubscription | None:
    """The term that matters now: live by start date, else the latest one."""
    live = [x for x in subs if x.status in LIVE_STATES and x.status != SubscriptionState.SCHEDULED]
    if live:
        return min(live, key=lambda x: x.start_date)
    scheduled = [x for x in subs if x.status == SubscriptionState.SCHEDULED]
    if scheduled:
        return min(scheduled, key=lambda x: x.start_date)
    return max(subs, key=lambda x: x.end_date) if subs else None


class MemberService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _today(self, s: AsyncSession, gym_id: uuid.UUID) -> date:
        return local_today((await s.get_one(Gym, gym_id)).timezone)

    async def get_member(
        self, s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID
    ) -> Member:
        member: Member | None = await s.scalar(
            scoped(select(Member).where(Member.id == member_id), ctx)
        )
        if member is None:
            raise NotFoundError("Member not found")
        return member

    # --- list --------------------------------------------------------------------------

    async def list_members(
        self,
        ctx: RequestContext,
        *,
        q: str | None,
        status: str | None,
        branch_id: uuid.UUID | None,
        expiring_within_days: int | None,
        with_balance: bool,
        page: int,
        page_size: int,
    ) -> tuple[list[MemberListRow], int]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            today = await self._today(s, gym_id)
            query = scoped(select(Member), ctx)
            if q:
                like = f"%{q.strip().lower()}%"
                digits = "".join(ch for ch in q if ch.isdigit())
                conds = [
                    func.lower(
                        func.concat(Member.first_name, " ", func.coalesce(Member.last_name, ""))
                    ).like(like),
                    func.lower(Member.member_code).like(like),
                    Member.email.ilike(like),
                ]
                if len(digits) >= 3:
                    conds.append(Member.phone.like(f"%{digits}%"))
                query = query.where(or_(*conds))
            if status:
                query = query.where(Member.status == status)
            if branch_id:
                query = query.where(Member.home_branch_id == branch_id)
            if expiring_within_days is not None:
                later = select(MemberSubscription.id).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.member_id == Member.id,
                    MemberSubscription.status == SubscriptionState.SCHEDULED,
                )
                query = query.where(
                    exists(
                        select(MemberSubscription.id).where(
                            MemberSubscription.gym_id == gym_id,
                            MemberSubscription.member_id == Member.id,
                            MemberSubscription.status.in_(
                                [
                                    SubscriptionState.ACTIVE,
                                    SubscriptionState.FROZEN,
                                    SubscriptionState.GRACE,
                                ]
                            ),
                            MemberSubscription.end_date
                            <= today + timedelta(days=expiring_within_days),
                        )
                    ),
                    ~exists(later),
                )
            if with_balance:
                paid = (
                    select(func.coalesce(func.sum(PaymentAllocation.amount_minor), 0))
                    .join(
                        Payment,
                        and_(Payment.id == PaymentAllocation.payment_id, Payment.gym_id == gym_id),
                    )
                    .where(
                        PaymentAllocation.gym_id == gym_id,
                        PaymentAllocation.subscription_id == MemberSubscription.id,
                        Payment.status == "recorded",
                    )
                    .scalar_subquery()
                )
                query = query.where(
                    exists(
                        select(MemberSubscription.id).where(
                            MemberSubscription.gym_id == gym_id,
                            MemberSubscription.member_id == Member.id,
                            MemberSubscription.amount_due_minor > paid,
                        )
                    )
                )
            total = int(await s.scalar(select(func.count()).select_from(query.subquery())) or 0)
            members = list(
                await s.scalars(
                    query.order_by(Member.first_name, Member.last_name, Member.id)
                    .limit(page_size)
                    .offset((page - 1) * page_size)
                )
            )
            rows = await self._decorate(s, gym_id, members)
            return rows, total

    async def _decorate(
        self, s: AsyncSession, gym_id: uuid.UUID, members: list[Member]
    ) -> list[MemberListRow]:
        ids = [m.id for m in members]
        subs: dict[uuid.UUID, list[MemberSubscription]] = {}
        if ids:
            for sub in await s.scalars(
                select(MemberSubscription).where(
                    MemberSubscription.gym_id == gym_id, MemberSubscription.member_id.in_(ids)
                )
            ):
                subs.setdefault(sub.member_id, []).append(sub)
        all_ids = [x.id for v in subs.values() for x in v]
        paid = await paid_by_subscription(s, gym_id, all_ids)
        branch_ids = {m.home_branch_id for m in members if m.home_branch_id}
        branches = (
            dict(
                (await s.execute(select(Branch.id, Branch.name).where(Branch.id.in_(branch_ids))))
                .tuples()
                .all()
            )
            if branch_ids
            else {}
        )
        return [
            MemberListRow(
                member=m,
                branch_name=branches.get(m.home_branch_id) if m.home_branch_id else None,
                current=current_term(subs.get(m.id, [])),
                balance_minor=sum(
                    x.amount_due_minor - paid.get(x.id, 0) for x in subs.get(m.id, [])
                ),
                has_app=m.gym_user_id is not None,
            )
            for m in members
        ]

    # --- detail ------------------------------------------------------------------------

    async def detail(self, ctx: RequestContext, member_id: uuid.UUID) -> MemberDetail:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            return await self.detail_in(s, ctx, await self.get_member(s, ctx, member_id))

    async def detail_in(self, s: AsyncSession, ctx: RequestContext, member: Member) -> MemberDetail:
        gym_id = member.gym_id
        today = await self._today(s, gym_id)
        subs = list(
            await s.scalars(
                select(MemberSubscription)
                .where(
                    MemberSubscription.gym_id == gym_id, MemberSubscription.member_id == member.id
                )
                .order_by(MemberSubscription.start_date.desc())
            )
        )
        paid = await paid_by_subscription(s, gym_id, [x.id for x in subs])
        freezes: dict[uuid.UUID, list[MembershipFreeze]] = {}
        if subs:
            for fr in await s.scalars(
                select(MembershipFreeze)
                .where(
                    MembershipFreeze.gym_id == gym_id,
                    MembershipFreeze.subscription_id.in_([x.id for x in subs]),
                )
                .order_by(MembershipFreeze.start_date)
            ):
                freezes.setdefault(fr.subscription_id, []).append(fr)
        payments = list(
            await s.scalars(
                select(Payment)
                .where(Payment.gym_id == gym_id, Payment.member_id == member.id)
                .order_by(Payment.paid_at.desc())
            )
        )
        allocs: dict[uuid.UUID, list[PaymentAllocation]] = {}
        if payments:
            for a in await s.scalars(
                select(PaymentAllocation).where(
                    PaymentAllocation.gym_id == gym_id,
                    PaymentAllocation.payment_id.in_([p.id for p in payments]),
                )
            ):
                allocs.setdefault(a.payment_id, []).append(a)
        from app.modules.auth.models import User  # local: avoid widening module imports

        notes: list[tuple[MemberNote, str | None]] = list(
            (
                await s.execute(
                    select(MemberNote, User.full_name)
                    .outerjoin(User, User.id == MemberNote.author_id)
                    .where(
                        MemberNote.gym_id == gym_id,
                        MemberNote.member_id == member.id,
                        MemberNote.deleted_at.is_(None),
                    )
                    .order_by(MemberNote.created_at.desc())
                    .limit(50)
                )
            )
            .tuples()
            .all()
        )
        app_status = "none"
        if member.gym_user_id:
            gu = await s.get(GymUser, member.gym_user_id)
            app_status = gu.status if gu else "none"
        elif await s.scalar(
            select(Invitation.id).where(
                Invitation.gym_id == gym_id,
                Invitation.member_id == member.id,
                Invitation.status == InvitationStatus.PENDING,
                Invitation.expires_at > utcnow(),
            )
        ):
            app_status = "invited"
        branch_name = (
            await s.scalar(select(Branch.name).where(Branch.id == member.home_branch_id))
            if member.home_branch_id
            else None
        )
        from app.modules.trainers.service import member_trainers

        return MemberDetail(
            trainers=await member_trainers(s, gym_id, member.id),
            member=member,
            branch_name=branch_name,
            terms=[TermView(x, paid.get(x.id, 0), freezes.get(x.id, [])) for x in subs],
            payments=[(p, allocs.get(p.id, [])) for p in payments],
            notes=notes,
            app_status=app_status,
            today=today,
        )

    # --- writes ------------------------------------------------------------------------

    async def _check_branch(
        self, s: AsyncSession, ctx: RequestContext, branch_id: uuid.UUID | None
    ) -> None:
        if branch_id is None:
            return
        ok = await s.scalar(
            select(Branch.id).where(
                Branch.id == branch_id, Branch.gym_id == ctx.tenant_id, Branch.status == "active"
            )
        )
        if ok is None:
            raise ValidationFailedError(
                "Choose an active branch of this gym", field="home_branch_id"
            )
        if ctx.branch_scope is not None and branch_id not in ctx.branch_scope:
            raise ValidationFailedError(
                "You can only add members to your branches", field="home_branch_id"
            )

    async def _duplicate_phone(
        self, s: AsyncSession, gym_id: uuid.UUID, phone: str, exclude: uuid.UUID | None
    ) -> None:
        q = select(Member.member_code).where(
            Member.gym_id == gym_id, Member.phone == phone, Member.deleted_at.is_(None)
        )
        if exclude:
            q = q.where(Member.id != exclude)
        code = await s.scalar(q.limit(1))
        if code:
            raise ConflictError(
                f"Member {code} already has this phone number. Confirm to save anyway.",
                code="DUPLICATE_PHONE",
            )

    async def create(
        self, ctx: RequestContext, data: dict[str, Any], *, allow_duplicate_phone: bool
    ) -> Member:
        ents = await EntitlementService(self.res).get(ctx.tenant_id)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            return await self.create_in(
                s, ctx, ents, data, allow_duplicate_phone=allow_duplicate_phone
            )

    async def create_in(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        ents: Entitlements,
        data: dict[str, Any],
        *,
        allow_duplicate_phone: bool,
    ) -> Member:
        gym_id = ctx.tenant_id
        await enforce_limit(s, ents, F.MEMBERS_MAX, usage_query(gym_id, F.MEMBERS_MAX))
        today = await self._today(s, gym_id)
        if ctx.branch_scope is not None and data.get("home_branch_id") is None:
            data["home_branch_id"] = ctx.branch_scope[0]
        await self._check_branch(s, ctx, data.get("home_branch_id"))
        if data.get("phone") and not allow_duplicate_phone:
            await self._duplicate_phone(s, gym_id, data["phone"], None)
        code = data.pop("member_code", None)
        if code:
            taken = await s.scalar(
                select(Member.id).where(
                    Member.gym_id == gym_id,
                    func.lower(Member.member_code) == code.lower(),
                    Member.deleted_at.is_(None),
                )
            )
            if taken:
                raise ConflictError("This member code is taken", code="DUPLICATE")
        else:
            code = f"M{await next_value(s, gym_id, 'member'):05d}"
        member = Member(
            gym_id=gym_id,
            member_code=code,
            joined_on=data.pop("joined_on", None) or today,
            status=MemberStatus.NONE,
            created_by=ctx.user_id,
            **data,
        )
        s.add(member)
        await s.flush()
        await audit.record(
            s,
            "member.created",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="member",
            entity_id=member.id,
            changes={"member_code": code},
            ip=ctx.ip,
        )
        return member

    async def update(
        self,
        ctx: RequestContext,
        member_id: uuid.UUID,
        changes: dict[str, Any],
        *,
        allow_duplicate_phone: bool,
    ) -> None:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            member = await self.get_member(s, ctx, member_id)
            if "home_branch_id" in changes:
                await self._check_branch(s, ctx, changes["home_branch_id"])
            if (
                changes.get("phone")
                and changes["phone"] != member.phone
                and not allow_duplicate_phone
            ):
                await self._duplicate_phone(s, gym_id, changes["phone"], member.id)
            if "member_code" in changes:
                code = changes["member_code"]
                if not code:
                    raise ValidationFailedError("Member code can't be empty", field="member_code")
                taken = await s.scalar(
                    select(Member.id).where(
                        Member.gym_id == gym_id,
                        func.lower(Member.member_code) == code.lower(),
                        Member.id != member.id,
                        Member.deleted_at.is_(None),
                    )
                )
                if taken:
                    raise ConflictError("This member code is taken", code="DUPLICATE")
            for key, value in changes.items():
                setattr(member, key, value)
            await audit.record(
                s,
                "member.updated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=member.id,
                changes={k: (str(v) if v is not None else None) for k, v in changes.items()},
                ip=ctx.ip,
            )

    async def archive(self, ctx: RequestContext, member_id: uuid.UUID) -> None:
        """Soft delete. Payments and terms stay for the ledger; app access is disabled."""
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            member = await self.get_member(s, ctx, member_id)
            live = await s.scalar(
                select(func.count()).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.member_id == member.id,
                    MemberSubscription.status.in_(LIVE_STATES),
                )
            )
            if live:
                raise ConflictError(
                    "Cancel the member's current membership before deleting them",
                    code="MEMBER_HAS_MEMBERSHIP",
                )
            member.deleted_at = utcnow()
            user_id = None
            if member.gym_user_id:
                gu = await s.get(GymUser, member.gym_user_id)
                if gu:
                    gu.status, user_id = "disabled", gu.user_id
            await audit.record(
                s,
                "member.deleted",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=member.id,
                ip=ctx.ip,
            )
        if user_id:
            from app.security.context import AuthzCache

            await AuthzCache(self.res).bump_user(user_id)

    async def add_note(
        self, ctx: RequestContext, member_id: uuid.UUID, body: str, visibility: str = "staff"
    ) -> MemberNote:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            member = await self.get_member(s, ctx, member_id)
            note = MemberNote(
                gym_id=gym_id,
                member_id=member.id,
                author_id=ctx.user_id,
                body=body,
                visibility=visibility,
            )
            s.add(note)
            await s.flush()
            return note

    async def invite(
        self, ctx: RequestContext, member_id: uuid.UUID, email: str | None
    ) -> tuple[Invitation, OutgoingEmail]:
        from app.modules.invitations.service import InvitationService
        from app.modules.tenants import service as tenants

        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            member = await self.get_member(s, ctx, member_id)
            if member.gym_user_id is not None:
                raise ConflictError("This member already has app access", code="DUPLICATE")
            address = (email or member.email or "").strip().lower()
            if not address:
                raise ValidationFailedError("Add the member's email first", field="email")
            if member.email != address:
                member.email = address
            role = await tenants.system_role(s, gym_id, "member")
            assert role is not None
            gym = await s.get_one(Gym, gym_id)
            inv, mail = await InvitationService(self.res).issue_in_session(
                s,
                gym,
                email=address,
                full_name=member.full_name,
                kind=GymUserKind.MEMBER,
                role=role,
                invited_by=ctx.user_id,
                ip=ctx.ip,
            )
            inv.member_id = member.id
            await s.flush()
            return inv, mail
