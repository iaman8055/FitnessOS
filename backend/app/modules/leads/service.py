"""Enquiry CRM (Phase 14, ADR-038).

Every query is filtered by the token's gym and the caller's branch scope on top of RLS. A lead
never becomes visible to members. Conversion runs the member, membership, payment and trainer
writes inside ONE tenant transaction (the ``*_in`` service helpers), so a failure in any part
leaves nothing behind, and a converted lead replays its result instead of converting twice.
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_day_bounds, local_today
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.leads.models import OPEN_STATUSES, Lead, LeadActivity, LeadFollowup
from app.modules.leads.schemas import (
    ActivityOut,
    AssigneeOut,
    ConvertBody,
    ConvertOut,
    FollowupComplete,
    FollowupCreate,
    FollowupOut,
    LeadCreate,
    LeadDetailOut,
    LeadOut,
    LeadUpdate,
    PipelineColumn,
    PipelineOut,
    PipelineStats,
)
from app.modules.members.models import Member
from app.modules.members.service import MemberService
from app.modules.memberships.models import MembershipPlan
from app.modules.memberships.service import MembershipService
from app.modules.payments.models import Payment
from app.modules.payments.service import PaymentService
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.tenants.models import Branch, Gym, GymUser, GymUserKind, GymUserStatus
from app.modules.trainers.service import TrainerService
from app.modules.whatsapp.models import WhatsAppConversation
from app.security.context import RequestContext

PIPELINE_ORDER = ("new", "contacted", "visit_scheduled", "interested", "follow_up")
PIPELINE_CARDS = 50
CLOSED_RECENT_DAYS = 30
MAX_FOLLOWUP_AHEAD = timedelta(days=366)


def scoped(q: Select[Any], ctx: RequestContext) -> Select[Any]:
    q = q.where(Lead.gym_id == ctx.tenant_id)
    if ctx.branch_scope is not None:
        q = q.where(or_(Lead.branch_id.is_(None), Lead.branch_id.in_(ctx.branch_scope)))
    return q


async def staff_names(
    s: AsyncSession, gym_id: uuid.UUID, ids: set[uuid.UUID | None]
) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await s.execute(
        select(GymUser.id, User.full_name)
        .join(User, User.id == GymUser.user_id)
        .where(GymUser.gym_id == gym_id, GymUser.id.in_(wanted))
    )
    return dict(rows.tuples().all())


async def user_names(s: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await s.execute(select(User.id, User.full_name).where(User.id.in_(wanted)))
    return dict(rows.tuples().all())


def add_activity(
    s: AsyncSession,
    lead: Lead,
    kind: str,
    body: str | None = None,
    *,
    data: dict[str, Any] | None = None,
    actor: uuid.UUID | None = None,
) -> None:
    s.add(
        LeadActivity(
            gym_id=lead.gym_id,
            lead_id=lead.id,
            kind=kind,
            body=body[:1000] if body else None,
            data=data,
            actor_user_id=actor,
        )
    )


async def refresh_next_followup(s: AsyncSession, lead: Lead) -> None:
    await s.flush()
    lead.next_followup_at = await s.scalar(
        select(func.min(LeadFollowup.due_at)).where(
            LeadFollowup.gym_id == lead.gym_id,
            LeadFollowup.lead_id == lead.id,
            LeadFollowup.done_at.is_(None),
            LeadFollowup.cancelled_at.is_(None),
        )
    )


async def cancel_open_followups(s: AsyncSession, lead: Lead) -> None:
    now = utcnow()
    for f in await s.scalars(
        select(LeadFollowup).where(
            LeadFollowup.gym_id == lead.gym_id,
            LeadFollowup.lead_id == lead.id,
            LeadFollowup.done_at.is_(None),
            LeadFollowup.cancelled_at.is_(None),
        )
    ):
        f.cancelled_at = now
    lead.next_followup_at = None


class LeadService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- helpers -----------------------------------------------------------------------

    async def _lead(
        self, s: AsyncSession, ctx: RequestContext, lead_id: uuid.UUID, *, lock: bool = False
    ) -> Lead:
        q = scoped(select(Lead).where(Lead.id == lead_id), ctx)
        lead: Lead | None = await s.scalar(q.with_for_update() if lock else q)
        if lead is None:
            raise NotFoundError("Enquiry not found")
        return lead

    async def _check_staff(
        self, s: AsyncSession, gym_id: uuid.UUID, gym_user_id: uuid.UUID | None, field: str
    ) -> None:
        if gym_user_id is None:
            return
        ok = await s.scalar(
            select(GymUser.id).where(
                GymUser.gym_id == gym_id,
                GymUser.id == gym_user_id,
                GymUser.kind != GymUserKind.MEMBER,
                GymUser.status == GymUserStatus.ACTIVE,
            )
        )
        if ok is None:
            raise ValidationFailedError("Choose an active staff member", field=field)

    async def _check_refs(self, s: AsyncSession, ctx: RequestContext, data: dict[str, Any]) -> None:
        gym_id = ctx.tenant_id
        branch_id = data.get("branch_id")
        if branch_id is not None:
            ok = await s.scalar(
                select(Branch.id).where(Branch.gym_id == gym_id, Branch.id == branch_id)
            )
            if ok is None or (ctx.branch_scope is not None and branch_id not in ctx.branch_scope):
                raise ValidationFailedError("Choose a branch you work at", field="branch_id")
        plan_id = data.get("interested_plan_id")
        if plan_id is not None:
            ok = await s.scalar(
                select(MembershipPlan.id).where(
                    MembershipPlan.gym_id == gym_id, MembershipPlan.id == plan_id
                )
            )
            if ok is None:
                raise ValidationFailedError("Plan not found", field="interested_plan_id")
        await self._check_staff(s, gym_id, data.get("assigned_to"), "assigned_to")

    async def _outs(self, s: AsyncSession, ctx: RequestContext, leads: list[Lead]) -> list[LeadOut]:
        if not leads:
            return []
        gym_id = ctx.tenant_id
        now = utcnow()
        plans = dict(
            (
                await s.execute(
                    select(MembershipPlan.id, MembershipPlan.name).where(
                        MembershipPlan.gym_id == gym_id,
                        MembershipPlan.id.in_(
                            {x.interested_plan_id for x in leads if x.interested_plan_id}
                        ),
                    )
                )
            )
            .tuples()
            .all()
        )
        branches = dict(
            (await s.execute(select(Branch.id, Branch.name).where(Branch.gym_id == gym_id)))
            .tuples()
            .all()
        )
        names = await staff_names(s, gym_id, {x.assigned_to for x in leads})
        convs = {
            lead_id: (cid, unread)
            for cid, lead_id, unread in (
                await s.execute(
                    select(
                        WhatsAppConversation.id,
                        WhatsAppConversation.lead_id,
                        WhatsAppConversation.unread_count,
                    ).where(
                        WhatsAppConversation.gym_id == gym_id,
                        WhatsAppConversation.lead_id.in_([x.id for x in leads]),
                    )
                )
            )
            .tuples()
            .all()
        }
        out = []
        for x in leads:
            conv = convs.get(x.id)
            out.append(
                LeadOut(
                    id=x.id,
                    name=x.name,
                    phone=x.phone,
                    email=x.email,
                    source=x.source,
                    interest=x.interest,
                    preferred_duration=x.preferred_duration,
                    interested_plan_id=x.interested_plan_id,
                    interested_plan_name=(
                        plans.get(x.interested_plan_id) if x.interested_plan_id else None
                    ),
                    branch_id=x.branch_id,
                    branch_name=branches.get(x.branch_id) if x.branch_id else None,
                    assigned_to=x.assigned_to,
                    assigned_name=names.get(x.assigned_to) if x.assigned_to else None,
                    status=x.status,
                    lost_reason=x.lost_reason,
                    next_followup_at=x.next_followup_at,
                    overdue=bool(
                        x.status in OPEN_STATUSES
                        and x.next_followup_at is not None
                        and x.next_followup_at < now
                    ),
                    last_contacted_at=x.last_contacted_at,
                    visit_at=x.visit_at,
                    converted_member_id=x.converted_member_id,
                    converted_at=x.converted_at,
                    whatsapp_opt_in_at=x.whatsapp_opt_in_at,
                    whatsapp_opt_out_at=x.whatsapp_opt_out_at,
                    conversation_id=conv[0] if conv else None,
                    unread_messages=conv[1] if conv else 0,
                    created_at=x.created_at,
                    updated_at=x.updated_at,
                )
            )
        return out

    async def _followup_outs(
        self, s: AsyncSession, gym_id: uuid.UUID, rows: list[tuple[LeadFollowup, Lead]]
    ) -> list[FollowupOut]:
        now = utcnow()
        names = await staff_names(s, gym_id, {f.assigned_to for f, _ in rows})
        return [
            FollowupOut(
                id=f.id,
                lead_id=lead.id,
                lead_name=lead.name,
                lead_phone=lead.phone,
                lead_status=lead.status,
                due_at=f.due_at,
                channel=f.channel,
                note=f.note,
                assigned_to=f.assigned_to,
                assigned_name=names.get(f.assigned_to) if f.assigned_to else None,
                done_at=f.done_at,
                outcome=f.outcome,
                cancelled_at=f.cancelled_at,
                overdue=f.done_at is None and f.cancelled_at is None and f.due_at < now,
            )
            for f, lead in rows
        ]

    async def detail_in(self, s: AsyncSession, ctx: RequestContext, lead: Lead) -> LeadDetailOut:
        await s.flush()
        await s.refresh(lead)
        gym_id = ctx.tenant_id
        (base,) = await self._outs(s, ctx, [lead])
        followups = list(
            await s.scalars(
                select(LeadFollowup)
                .where(LeadFollowup.gym_id == gym_id, LeadFollowup.lead_id == lead.id)
                .order_by(LeadFollowup.done_at.is_not(None), LeadFollowup.due_at.desc())
                .limit(100)
            )
        )
        activities = list(
            await s.scalars(
                select(LeadActivity)
                .where(LeadActivity.gym_id == gym_id, LeadActivity.lead_id == lead.id)
                .order_by(LeadActivity.created_at.desc())
                .limit(200)
            )
        )
        actors = await user_names(s, {a.actor_user_id for a in activities})
        member = None
        if lead.converted_member_id:
            member = await s.scalar(
                select(Member).where(Member.gym_id == gym_id, Member.id == lead.converted_member_id)
            )
        return LeadDetailOut(
            **base.model_dump(),
            followups=await self._followup_outs(s, gym_id, [(f, lead) for f in followups]),
            activities=[
                ActivityOut(
                    id=a.id,
                    kind=a.kind,
                    body=a.body,
                    data=a.data,
                    actor_name=actors.get(a.actor_user_id) if a.actor_user_id else None,
                    created_at=a.created_at,
                )
                for a in activities
            ],
            member_name=(
                " ".join(p for p in (member.first_name, member.last_name) if p) if member else None
            ),
            member_code=member.member_code if member else None,
        )

    # --- reads -------------------------------------------------------------------------

    async def list_leads(
        self,
        ctx: RequestContext,
        *,
        q: str | None,
        statuses: list[str] | None,
        source: str | None,
        assigned_to: uuid.UUID | None,
        mine: bool,
        due: str | None,
        branch_id: uuid.UUID | None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeadOut], int]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            query = scoped(select(Lead), ctx)
            if q:
                like = f"%{q.strip().lower()}%"
                digits = "".join(ch for ch in q if ch.isdigit())
                conds = [func.lower(Lead.name).like(like), Lead.email.ilike(like)]
                if len(digits) >= 4:
                    conds.append(Lead.phone.like(f"%{digits}%"))
                query = query.where(or_(*conds))
            if statuses:
                query = query.where(Lead.status.in_(statuses))
            if source:
                query = query.where(Lead.source == source)
            if mine:
                query = query.where(Lead.assigned_to == ctx.gym_user_id)
            elif assigned_to:
                query = query.where(Lead.assigned_to == assigned_to)
            if branch_id:
                query = query.where(Lead.branch_id == branch_id)
            now = utcnow()
            if due == "overdue":
                query = query.where(Lead.status.in_(OPEN_STATUSES), Lead.next_followup_at < now)
            elif due == "today":
                tz = (await s.get_one(Gym, gym_id)).timezone
                _, end = local_day_bounds(local_today(tz), tz)
                query = query.where(Lead.status.in_(OPEN_STATUSES), Lead.next_followup_at < end)
            elif due == "none":
                query = query.where(Lead.status.in_(OPEN_STATUSES), Lead.next_followup_at.is_(None))
            total = await s.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = list(
                await s.scalars(
                    query.order_by(Lead.next_followup_at.asc().nulls_last(), Lead.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            return await self._outs(s, ctx, rows), total

    async def pipeline(
        self, ctx: RequestContext, *, mine: bool, branch_id: uuid.UUID | None
    ) -> PipelineOut:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get_one(Gym, gym_id)
            now = utcnow()
            today = local_today(gym.timezone)
            day_start, day_end = local_day_bounds(today, gym.timezone)
            month_start, _ = local_day_bounds(today.replace(day=1), gym.timezone)

            def base() -> Select[Any]:
                query = scoped(select(Lead), ctx)
                if mine:
                    query = query.where(Lead.assigned_to == ctx.gym_user_id)
                if branch_id:
                    query = query.where(Lead.branch_id == branch_id)
                return query

            all_leads = base().subquery()
            counts: dict[str, int] = dict(
                (
                    await s.execute(
                        select(all_leads.c.status, func.count()).group_by(all_leads.c.status)
                    )
                )
                .tuples()
                .all()
            )
            columns: list[PipelineColumn] = []
            recent = now - timedelta(days=CLOSED_RECENT_DAYS)
            for status in (*PIPELINE_ORDER, "converted", "lost"):
                query = base().where(Lead.status == status)
                if status in ("converted", "lost"):
                    query = query.where(Lead.updated_at >= recent).order_by(Lead.updated_at.desc())
                    count = await s.scalar(select(func.count()).select_from(query.subquery()))
                else:
                    query = query.order_by(
                        Lead.next_followup_at.asc().nulls_last(), Lead.created_at.desc()
                    )
                    count = counts.get(status, 0)
                rows = list(await s.scalars(query.limit(PIPELINE_CARDS)))
                columns.append(
                    PipelineColumn(
                        status=status,
                        count=count or 0,
                        leads=await self._outs(s, ctx, rows),
                    )
                )

            sub = all_leads

            async def tally(*conds: Any) -> int:
                return await s.scalar(select(func.count()).select_from(sub).where(*conds)) or 0

            open_ = await tally(sub.c.status.in_(OPEN_STATUSES))
            new_month = await tally(sub.c.created_at >= month_start)
            conv_month = await tally(sub.c.status == "converted", sub.c.converted_at >= month_start)
            lost_month = await tally(sub.c.status == "lost", sub.c.updated_at >= month_start)
            due_today = await tally(
                sub.c.status.in_(OPEN_STATUSES),
                sub.c.next_followup_at >= day_start,
                sub.c.next_followup_at < day_end,
                sub.c.next_followup_at >= now,
            )
            overdue = await tally(sub.c.status.in_(OPEN_STATUSES), sub.c.next_followup_at < now)
            since = now - timedelta(days=90)
            conv_90 = await tally(sub.c.status == "converted", sub.c.converted_at >= since)
            lost_90 = await tally(sub.c.status == "lost", sub.c.updated_at >= since)
            by_source: dict[str, int] = dict(
                (
                    await s.execute(
                        select(sub.c.source, func.count())
                        .where(sub.c.created_at >= since)
                        .group_by(sub.c.source)
                    )
                )
                .tuples()
                .all()
            )
            return PipelineOut(
                columns=columns,
                stats=PipelineStats(
                    open=open_,
                    new_this_month=new_month,
                    converted_this_month=conv_month,
                    lost_this_month=lost_month,
                    followups_due_today=due_today,
                    followups_overdue=overdue,
                    conversion_rate_90d=(
                        round(conv_90 / (conv_90 + lost_90), 3) if conv_90 + lost_90 else None
                    ),
                    by_source_90d={str(k): int(v) for k, v in by_source.items()},
                ),
            )

    async def followups(self, ctx: RequestContext, *, window: str, mine: bool) -> list[FollowupOut]:
        """Open follow-ups: ``due`` = overdue + rest of today, ``week`` = the next 7 days."""
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            tz = (await s.get_one(Gym, gym_id)).timezone
            today = local_today(tz)
            _, end = local_day_bounds(today + timedelta(days=6 if window == "week" else 0), tz)
            query = (
                select(LeadFollowup, Lead)
                .join(
                    Lead,
                    (Lead.gym_id == LeadFollowup.gym_id) & (Lead.id == LeadFollowup.lead_id),
                )
                .where(
                    LeadFollowup.gym_id == gym_id,
                    LeadFollowup.done_at.is_(None),
                    LeadFollowup.cancelled_at.is_(None),
                    LeadFollowup.due_at < end,
                    Lead.status.in_(OPEN_STATUSES),
                )
                .order_by(LeadFollowup.due_at)
                .limit(200)
            )
            if ctx.branch_scope is not None:
                query = query.where(
                    or_(Lead.branch_id.is_(None), Lead.branch_id.in_(ctx.branch_scope))
                )
            if mine:
                query = query.where(
                    or_(
                        LeadFollowup.assigned_to == ctx.gym_user_id,
                        LeadFollowup.assigned_to.is_(None) & (Lead.assigned_to == ctx.gym_user_id),
                    )
                )
            rows = [(f, lead) for f, lead in (await s.execute(query)).tuples().all()]
            return await self._followup_outs(s, gym_id, rows)

    async def assignees(self, ctx: RequestContext) -> list[AssigneeOut]:
        """Active staff, owners and trainers who can own an enquiry."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            rows = await s.execute(
                select(GymUser.id, User.full_name, GymUser.kind)
                .join(User, User.id == GymUser.user_id)
                .where(
                    GymUser.gym_id == ctx.tenant_id,
                    GymUser.kind != GymUserKind.MEMBER,
                    GymUser.status == GymUserStatus.ACTIVE,
                )
                .order_by(User.full_name)
            )
            return [
                AssigneeOut(gym_user_id=gid, name=name, kind=kind)
                for gid, name, kind in rows.tuples().all()
            ]

    async def detail(self, ctx: RequestContext, lead_id: uuid.UUID) -> LeadDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            return await self.detail_in(s, ctx, await self._lead(s, ctx, lead_id))

    # --- writes ------------------------------------------------------------------------

    async def create(self, ctx: RequestContext, body: LeadCreate) -> LeadDetailOut:
        gym_id = ctx.tenant_id
        data = body.model_dump(
            exclude={"note", "first_followup_at", "whatsapp_opt_in", "allow_duplicate"}
        )
        if data.get("source") is None:
            data["source"] = "walk_in"
        async with self.res.db.tenant_transaction(gym_id) as s:
            if ctx.branch_scope is not None and data.get("branch_id") is None:
                data["branch_id"] = ctx.branch_scope[0]
            await self._check_refs(s, ctx, data)
            if not body.allow_duplicate:
                await self._duplicates(s, ctx, body.phone, body.email)
            now = utcnow()
            lead = Lead(
                gym_id=gym_id,
                status="new",
                created_by=ctx.user_id,
                assigned_to=data.pop("assigned_to") or ctx.gym_user_id,
                whatsapp_opt_in_at=now if body.whatsapp_opt_in else None,
                **data,
            )
            s.add(lead)
            await s.flush()
            add_activity(s, lead, "created", data={"source": lead.source}, actor=ctx.user_id)
            if body.note:
                add_activity(s, lead, "note", body.note, actor=ctx.user_id)
            if body.whatsapp_opt_in:
                add_activity(s, lead, "opt_in", "Agreed to WhatsApp messages", actor=ctx.user_id)
            if body.first_followup_at:
                await self._add_followup(
                    s, ctx, lead, FollowupCreate(due_at=body.first_followup_at)
                )
            if lead.phone:
                await self._link_conversation(s, lead)
            await audit.record(
                s,
                "lead.created",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="lead",
                entity_id=lead.id,
                changes={"source": lead.source},
                ip=ctx.ip,
            )
            return await self.detail_in(s, ctx, lead)

    async def _duplicates(
        self, s: AsyncSession, ctx: RequestContext, phone: str | None, email: str | None
    ) -> None:
        gym_id = ctx.tenant_id
        conds = []
        if phone:
            conds.append(Lead.phone == phone)
        if email:
            conds.append(func.lower(Lead.email) == email.lower())
        if not conds:
            return
        existing = await s.scalar(
            select(Lead)
            .where(Lead.gym_id == gym_id, Lead.status.in_(OPEN_STATUSES), or_(*conds))
            .limit(1)
        )
        if existing is not None:
            raise ConflictError(
                f"{existing.name} is already an open enquiry with this phone or email.",
                code="DUPLICATE_LEAD",
                extra={"lead_id": str(existing.id)},
            )
        if phone:
            member = await s.scalar(
                select(Member).where(
                    Member.gym_id == gym_id, Member.phone == phone, Member.deleted_at.is_(None)
                )
            )
            if member is not None:
                raise ConflictError(
                    f"Member {member.member_code} already has this phone number.",
                    code="EXISTING_MEMBER",
                    extra={"member_id": str(member.id)},
                )

    async def _link_conversation(self, s: AsyncSession, lead: Lead) -> None:
        conv = await s.scalar(
            select(WhatsAppConversation).where(
                WhatsAppConversation.gym_id == lead.gym_id,
                WhatsAppConversation.contact_phone == lead.phone,
            )
        )
        if conv is not None and conv.lead_id is None and conv.member_id is None:
            conv.lead_id = lead.id

    async def update(
        self, ctx: RequestContext, lead_id: uuid.UUID, body: LeadUpdate
    ) -> LeadDetailOut:
        gym_id = ctx.tenant_id
        fields = body.model_dump(exclude_unset=True)
        async with self.res.db.tenant_transaction(gym_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            if lead.status == "converted":
                raise ConflictError(
                    "This enquiry is already a member; edit the member instead",
                    code="LEAD_CONVERTED",
                )
            await self._check_refs(s, ctx, fields)
            opt_in = fields.pop("whatsapp_opt_in", None)
            status = fields.pop("status", None)
            lost_reason = fields.pop("lost_reason", None)
            changes: dict[str, Any] = {}
            for key, value in fields.items():
                if key in ("source", "name") and value is None:
                    continue
                if getattr(lead, key) != value:
                    changes[key] = value
                    setattr(lead, key, value)
            if "assigned_to" in changes:
                names = await staff_names(s, gym_id, {lead.assigned_to})
                add_activity(
                    s,
                    lead,
                    "assigned",
                    names.get(lead.assigned_to) if lead.assigned_to else "Unassigned",
                    actor=ctx.user_id,
                )
            if "visit_at" in changes and lead.visit_at and status is None:
                status = "visit_scheduled"
            if status is not None and status != lead.status:
                await self._set_status(s, ctx, lead, status, lost_reason)
                changes["status"] = status
            elif lost_reason is not None and lead.status == "lost":
                lead.lost_reason = lost_reason
            if opt_in is not None:
                self._set_opt_in(s, ctx, lead, opt_in)
            if "phone" in changes and lead.phone:
                await self._link_conversation(s, lead)
            if changes:
                await audit.record(
                    s,
                    "lead.updated",
                    gym_id=gym_id,
                    actor_user_id=ctx.user_id,
                    entity_type="lead",
                    entity_id=lead.id,
                    changes={k: str(v) for k, v in changes.items()},
                    ip=ctx.ip,
                )
            return await self.detail_in(s, ctx, lead)

    def _set_opt_in(self, s: AsyncSession, ctx: RequestContext, lead: Lead, opt_in: bool) -> None:
        now = utcnow()
        if opt_in and (lead.whatsapp_opt_in_at is None or lead.whatsapp_opt_out_at):
            lead.whatsapp_opt_in_at, lead.whatsapp_opt_out_at = now, None
            add_activity(s, lead, "opt_in", "Agreed to WhatsApp messages", actor=ctx.user_id)
        elif not opt_in and lead.whatsapp_opt_in_at and lead.whatsapp_opt_out_at is None:
            lead.whatsapp_opt_out_at = now
            add_activity(s, lead, "opt_out", "Withdrew WhatsApp consent", actor=ctx.user_id)

    async def _set_status(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        lead: Lead,
        status: str,
        lost_reason: str | None,
    ) -> None:
        old = lead.status
        if status == "lost":
            reason = lost_reason or lead.lost_reason
            if not reason:
                raise ValidationFailedError("Say why the enquiry was lost", field="lost_reason")
            lead.lost_reason = reason
            await cancel_open_followups(s, lead)
        elif old == "lost":
            lead.lost_reason = None
        if status == "contacted" and lead.last_contacted_at is None:
            lead.last_contacted_at = utcnow()
        lead.status = status
        add_activity(
            s,
            lead,
            "status",
            lead.lost_reason if status == "lost" else None,
            data={"from": old, "to": status},
            actor=ctx.user_id,
        )

    async def add_note(self, ctx: RequestContext, lead_id: uuid.UUID, body: str) -> LeadDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            add_activity(s, lead, "note", body, actor=ctx.user_id)
            lead.updated_at = utcnow()
            return await self.detail_in(s, ctx, lead)

    async def _add_followup(
        self, s: AsyncSession, ctx: RequestContext, lead: Lead, body: FollowupCreate
    ) -> LeadFollowup:
        now = utcnow()
        if body.due_at < now - timedelta(days=1) or body.due_at > now + MAX_FOLLOWUP_AHEAD:
            raise ValidationFailedError(
                "Pick a time between yesterday and a year from now", field="due_at"
            )
        await self._check_staff(s, lead.gym_id, body.assigned_to, "assigned_to")
        f = LeadFollowup(
            gym_id=lead.gym_id,
            lead_id=lead.id,
            due_at=body.due_at,
            channel=body.channel,
            note=body.note,
            assigned_to=body.assigned_to or lead.assigned_to or ctx.gym_user_id,
            created_by=ctx.user_id,
        )
        s.add(f)
        add_activity(
            s,
            lead,
            "followup_scheduled",
            body.note,
            data={"due_at": body.due_at.isoformat(), "channel": body.channel},
            actor=ctx.user_id,
        )
        await refresh_next_followup(s, lead)
        return f

    async def add_followup(
        self, ctx: RequestContext, lead_id: uuid.UUID, body: FollowupCreate
    ) -> LeadDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            if lead.status not in OPEN_STATUSES:
                raise ConflictError(
                    "Reopen the enquiry before scheduling a follow-up", code="LEAD_CLOSED"
                )
            await self._add_followup(s, ctx, lead, body)
            return await self.detail_in(s, ctx, lead)

    async def _followup(self, s: AsyncSession, lead: Lead, followup_id: uuid.UUID) -> LeadFollowup:
        f: LeadFollowup | None = await s.scalar(
            select(LeadFollowup)
            .where(
                LeadFollowup.gym_id == lead.gym_id,
                LeadFollowup.lead_id == lead.id,
                LeadFollowup.id == followup_id,
            )
            .with_for_update()
        )
        if f is None:
            raise NotFoundError("Follow-up not found")
        if f.done_at is not None or f.cancelled_at is not None:
            raise ConflictError("This follow-up is already closed", code="FOLLOWUP_CLOSED")
        return f

    async def complete_followup(
        self,
        ctx: RequestContext,
        lead_id: uuid.UUID,
        followup_id: uuid.UUID,
        body: FollowupComplete,
    ) -> LeadDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            f = await self._followup(s, lead, followup_id)
            now = utcnow()
            f.done_at, f.outcome, f.done_by = now, body.outcome, ctx.user_id
            lead.last_contacted_at = now
            add_activity(
                s,
                lead,
                "followup_done",
                body.outcome,
                data={"channel": f.channel},
                actor=ctx.user_id,
            )
            status = body.status or ("contacted" if lead.status == "new" else None)
            if status and status != lead.status and lead.status != "converted":
                await self._set_status(s, ctx, lead, status, body.lost_reason)
            if body.next_followup is not None and lead.status in OPEN_STATUSES:
                await self._add_followup(s, ctx, lead, body.next_followup)
            await refresh_next_followup(s, lead)
            return await self.detail_in(s, ctx, lead)

    async def cancel_followup(
        self, ctx: RequestContext, lead_id: uuid.UUID, followup_id: uuid.UUID
    ) -> LeadDetailOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            f = await self._followup(s, lead, followup_id)
            f.cancelled_at = utcnow()
            add_activity(s, lead, "followup_cancelled", f.note, actor=ctx.user_id)
            await refresh_next_followup(s, lead)
            return await self.detail_in(s, ctx, lead)

    # --- conversion ----------------------------------------------------------------------

    def _require(self, ctx: RequestContext, permission: str, what: str) -> None:
        if not ctx.has(permission):
            raise ForbiddenError(f"You don't have permission to {what}")

    async def convert(
        self, ctx: RequestContext, lead_id: uuid.UUID, body: ConvertBody
    ) -> ConvertOut:
        """Member (+ membership, payment, trainer) in one transaction; replays if done."""
        gym_id = ctx.tenant_id
        if body.member is not None:
            self._require(ctx, "members.create", "add members")
        if body.membership is not None:
            self._require(ctx, "memberships.sell", "sell memberships")
        if body.payment is not None:
            self._require(ctx, "payments.record", "record payments")
        if body.trainer is not None:
            self._require(ctx, "trainers.manage", "assign trainers")
        ents = await EntitlementService(self.res).get(gym_id)
        async with self.res.db.tenant_transaction(gym_id) as s:
            lead = await self._lead(s, ctx, lead_id, lock=True)
            if lead.status == "converted":
                return await self._replay(s, lead)

            members = MemberService(self.res)
            created = body.member is not None
            if body.member is not None:
                data = body.member.model_dump()
                if data.get("home_branch_id") is None:
                    data["home_branch_id"] = lead.branch_id
                member = await members.create_in(
                    s, ctx, ents, data, allow_duplicate_phone=body.allow_duplicate_phone
                )
            else:
                assert body.existing_member_id is not None
                member = await members.get_member(s, ctx, body.existing_member_id)

            sub_id = payment_id = receipt = assignment_id = None
            if body.membership is not None:
                m = body.membership
                sub = await MembershipService(self.res).sell_in(
                    s,
                    ctx,
                    member.id,
                    plan_id=m.plan_id,
                    start_date=m.start_date,
                    discount_minor=m.discount_minor,
                    discount_reason=m.discount_reason,
                )
                sub_id = sub.id
            if body.payment is not None:
                p = body.payment
                payment = await PaymentService(self.res).record_in(
                    s,
                    ctx,
                    member_id=member.id,
                    amount_minor=p.amount_minor,
                    method=p.method,
                    paid_at=None,
                    reference=p.reference,
                    notes="Paid at sign-up (enquiry conversion)",
                    allocations=None,
                    idempotency_key=f"lead-convert:{lead.id}",
                )
                payment_id, receipt = payment.id, payment.receipt_no
            if body.trainer is not None:
                assignment = await TrainerService(self.res).assign_in(
                    s, ctx, body.trainer.trainer_gym_user_id, member.id, body.trainer.role
                )
                assignment_id = assignment.id

            now = utcnow()
            old = lead.status
            lead.status, lead.converted_member_id, lead.converted_at = "converted", member.id, now
            lead.lost_reason = None
            await cancel_open_followups(s, lead)
            add_activity(
                s,
                lead,
                "converted",
                f"Became member {member.member_code}",
                data={
                    "from": old,
                    "member_id": str(member.id),
                    "subscription_id": str(sub_id) if sub_id else None,
                    "payment_id": str(payment_id) if payment_id else None,
                    "assignment_id": str(assignment_id) if assignment_id else None,
                    "created_member": created,
                },
                actor=ctx.user_id,
            )
            conv = await s.scalar(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.gym_id == gym_id,
                    WhatsAppConversation.lead_id == lead.id,
                )
            )
            if conv is not None:
                conv.member_id = member.id
            await audit.record(
                s,
                "lead.converted",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="lead",
                entity_id=lead.id,
                changes={
                    "member_id": str(member.id),
                    "created_member": created,
                    "subscription_id": str(sub_id) if sub_id else None,
                    "payment_id": str(payment_id) if payment_id else None,
                },
                ip=ctx.ip,
            )
            return ConvertOut(
                lead_id=lead.id,
                member_id=member.id,
                member_code=member.member_code,
                created_member=created,
                subscription_id=sub_id,
                payment_id=payment_id,
                receipt_no=receipt,
                assignment_id=assignment_id,
            )

    async def _replay(self, s: AsyncSession, lead: Lead) -> ConvertOut:
        """A repeated convert (double click, retry) returns what the first one did."""
        act = await s.scalar(
            select(LeadActivity)
            .where(
                LeadActivity.gym_id == lead.gym_id,
                LeadActivity.lead_id == lead.id,
                LeadActivity.kind == "converted",
            )
            .order_by(LeadActivity.created_at.desc())
            .limit(1)
        )
        data = (act.data if act else None) or {}
        member = await s.get_one(Member, lead.converted_member_id)

        def _id(key: str) -> uuid.UUID | None:
            value = data.get(key)
            return uuid.UUID(value) if value else None

        payment_id = _id("payment_id")
        receipt = None
        if payment_id:
            receipt = await s.scalar(
                select(Payment.receipt_no).where(
                    Payment.gym_id == lead.gym_id, Payment.id == payment_id
                )
            )
        return ConvertOut(
            lead_id=lead.id,
            member_id=member.id,
            member_code=member.member_code,
            created_member=bool(data.get("created_member", True)),
            subscription_id=_id("subscription_id"),
            payment_id=payment_id,
            receipt_no=receipt,
            assignment_id=_id("assignment_id"),
        )
