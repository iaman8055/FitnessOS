"""Notices (with per-person read receipts) and events (registration with capacity and a
first-come waitlist; a cancellation promotes the next person in line)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.community.common import (
    ELIGIBLE,
    Viewer,
    branch_names,
    check_branch,
    member_in_gym,
    own_member,
    viewer,
)
from app.modules.community.feed import add_system_post, hide_system_post
from app.modules.community.models import EventRegistration, GymEvent, Notice, NoticeRead
from app.modules.community.schemas import EventCreate, EventUpdate, NoticeCreate, NoticeUpdate
from app.modules.members.models import Member
from app.security.context import RequestContext

# --- notices -------------------------------------------------------------------------------


def _live(n: Notice, now: datetime) -> bool:
    return (
        n.status == "published"
        and n.publish_at <= now
        and (n.expires_at is None or n.expires_at > now)
    )


class NoticeService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _out(
        self, s: AsyncSession, ctx: RequestContext, notices: list[Notice], v: Viewer
    ) -> list[dict[str, Any]]:
        ids = [n.id for n in notices]
        now = utcnow()
        counts: dict[uuid.UUID, int] = {}
        mine: set[uuid.UUID] = set()
        if ids:
            if v.staff:
                counts = dict(
                    (
                        await s.execute(
                            select(NoticeRead.notice_id, func.count())
                            .where(
                                NoticeRead.gym_id == ctx.tenant_id, NoticeRead.notice_id.in_(ids)
                            )
                            .group_by(NoticeRead.notice_id)
                        )
                    )
                    .tuples()
                    .all()
                )
            mine = set(
                await s.scalars(
                    select(NoticeRead.notice_id).where(
                        NoticeRead.gym_id == ctx.tenant_id,
                        NoticeRead.notice_id.in_(ids),
                        NoticeRead.gym_user_id == v.gym_user_id,
                    )
                )
            )
        return [
            {
                "id": n.id,
                "title": n.title,
                "body": n.body,
                "category": n.category,
                "priority": n.priority,
                "branch_ids": list(n.branch_ids),
                "status": n.status,
                "publish_at": n.publish_at,
                "expires_at": n.expires_at,
                "created_at": n.created_at,
                "read_count": int(counts.get(n.id, 0)) if v.staff else None,
                "is_read": n.id in mine,
                "live": _live(n, now),
            }
            for n in notices
        ]

    async def list_all(self, ctx: RequestContext, include_all: bool) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            now = utcnow()
            q = select(Notice).where(Notice.gym_id == ctx.tenant_id)
            if not (v.staff and include_all):
                q = q.where(
                    Notice.status == "published",
                    Notice.publish_at <= now,
                    or_(Notice.expires_at.is_(None), Notice.expires_at > now),
                )
            rows = [
                n
                for n in await s.scalars(q.order_by(Notice.publish_at.desc()).limit(200))
                if not n.branch_ids or any(v.sees_branch(b, ctx.branch_scope) for b in n.branch_ids)
            ]
            rows.sort(key=lambda n: (n.priority != "important", -n.publish_at.timestamp()))
            return await self._out(s, ctx, rows, v)

    async def create(self, ctx: RequestContext, body: NoticeCreate) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            for b in body.branch_ids:
                await check_branch(s, ctx, b)
            publish_at = body.publish_at or utcnow()
            if body.expires_at is not None and body.expires_at <= publish_at:
                raise ValidationFailedError("Expiry must be after publishing", field="expires_at")
            n = Notice(
                gym_id=ctx.tenant_id,
                title=body.title,
                body=body.body,
                category=body.category,
                priority=body.priority,
                branch_ids=list(dict.fromkeys(body.branch_ids)),
                status="published" if body.publish else "draft",
                publish_at=publish_at,
                expires_at=body.expires_at,
                created_by=ctx.user_id,
            )
            s.add(n)
            await s.flush()
            await s.refresh(n)
            await audit.record(
                s,
                "notice.created",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="notice",
                entity_id=n.id,
                changes={"status": n.status},
                ip=ctx.ip,
            )
            return (await self._out(s, ctx, [n], v))[0]

    async def update(
        self, ctx: RequestContext, notice_id: uuid.UUID, body: NoticeUpdate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            n: Notice | None = await s.scalar(
                select(Notice)
                .where(Notice.gym_id == ctx.tenant_id, Notice.id == notice_id)
                .with_for_update()
            )
            if n is None:
                raise NotFoundError("Notice not found")
            data = body.model_dump(exclude_unset=True)
            for b in data.get("branch_ids") or []:
                await check_branch(s, ctx, b)
            for key, value in data.items():
                if key == "branch_ids":
                    value = list(dict.fromkeys(value or []))
                if value is None and key not in {"expires_at"}:
                    continue
                setattr(n, key, value)
            if n.expires_at is not None and n.expires_at <= n.publish_at:
                raise ValidationFailedError("Expiry must be after publishing", field="expires_at")
            await audit.record(
                s,
                "notice.updated",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="notice",
                entity_id=n.id,
                changes={k: str(v) for k, v in data.items() if k not in {"body"}},
                ip=ctx.ip,
            )
            return (await self._out(s, ctx, [n], v))[0]

    async def mark_read(self, ctx: RequestContext, notice_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            n = await s.scalar(
                select(Notice).where(Notice.gym_id == ctx.tenant_id, Notice.id == notice_id)
            )
            if n is None or (not v.staff and not _live(n, utcnow())):
                raise NotFoundError("Notice not found")
            await s.execute(
                insert(NoticeRead)
                .values(
                    id=uuid.uuid4(),
                    gym_id=ctx.tenant_id,
                    notice_id=n.id,
                    gym_user_id=v.gym_user_id,
                    read_at=utcnow(),
                )
                .on_conflict_do_nothing()
            )


# --- events --------------------------------------------------------------------------------


class EventService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _event(
        self, s: AsyncSession, ctx: RequestContext, event_id: uuid.UUID, *, lock: bool = False
    ) -> GymEvent:
        q = select(GymEvent).where(GymEvent.gym_id == ctx.tenant_id, GymEvent.id == event_id)
        if lock:
            q = q.with_for_update()
        e: GymEvent | None = await s.scalar(q)
        if e is None:
            raise NotFoundError("Event not found")
        return e

    async def _out(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        events: list[GymEvent],
        member: Member | None,
    ) -> list[dict[str, Any]]:
        ids = [e.id for e in events]
        counts: dict[tuple[uuid.UUID, str], int] = {}
        mine: dict[uuid.UUID, EventRegistration] = {}
        positions: dict[uuid.UUID, int] = {}
        if ids:
            for eid, status, n in (
                (
                    await s.execute(
                        select(EventRegistration.event_id, EventRegistration.status, func.count())
                        .where(
                            EventRegistration.gym_id == ctx.tenant_id,
                            EventRegistration.event_id.in_(ids),
                        )
                        .group_by(EventRegistration.event_id, EventRegistration.status)
                    )
                )
                .tuples()
                .all()
            ):
                counts[(eid, status)] = int(n)
            if member is not None:
                for r in await s.scalars(
                    select(EventRegistration).where(
                        EventRegistration.gym_id == ctx.tenant_id,
                        EventRegistration.event_id.in_(ids),
                        EventRegistration.member_id == member.id,
                    )
                ):
                    mine[r.event_id] = r
                    if r.status == "waitlisted":
                        positions[r.event_id] = 1 + int(
                            await s.scalar(
                                select(func.count()).where(
                                    EventRegistration.gym_id == ctx.tenant_id,
                                    EventRegistration.event_id == r.event_id,
                                    EventRegistration.status == "waitlisted",
                                    EventRegistration.queued_at < r.queued_at,
                                )
                            )
                            or 0
                        )
        branches = await branch_names(s, ctx.tenant_id)
        now = utcnow()
        out = []
        for e in events:
            taken = counts.get((e.id, "registered"), 0) + counts.get((e.id, "attended"), 0)
            out.append(
                {
                    "id": e.id,
                    "title": e.title,
                    "description": e.description,
                    "branch_id": e.branch_id,
                    "branch_name": branches.get(e.branch_id) if e.branch_id else None,
                    "location": e.location,
                    "starts_at": e.starts_at,
                    "ends_at": e.ends_at,
                    "capacity": e.capacity,
                    "registration_closes_at": e.registration_closes_at,
                    "status": e.status,
                    "cancel_reason": e.cancel_reason,
                    "registered": taken,
                    "waitlisted": counts.get((e.id, "waitlisted"), 0),
                    "attended": counts.get((e.id, "attended"), 0),
                    "spots_left": max(e.capacity - taken, 0) if e.capacity else None,
                    "registration_open": _open(e, now),
                    "my_status": mine[e.id].status if e.id in mine else None,
                    "my_waitlist_position": positions.get(e.id),
                }
            )
        return out

    async def list_all(self, ctx: RequestContext, include_past: bool) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            q = select(GymEvent).where(GymEvent.gym_id == ctx.tenant_id)
            if not v.staff:
                q = q.where(GymEvent.status.in_(("published", "cancelled")))
            if not include_past:
                q = q.where(GymEvent.ends_at > utcnow())
            q = q.order_by(GymEvent.starts_at.desc() if include_past else GymEvent.starts_at)
            rows = [
                e
                for e in await s.scalars(q.limit(200))
                if v.sees_branch(e.branch_id, ctx.branch_scope)
            ]
            return await self._out(s, ctx, rows, v.member)

    async def get(self, ctx: RequestContext, event_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            e = await self._event(s, ctx, event_id)
            if not v.sees_branch(e.branch_id, ctx.branch_scope) or (
                not v.staff and e.status == "draft"
            ):
                raise NotFoundError("Event not found")
            return (await self._out(s, ctx, [e], v.member))[0]

    async def create(self, ctx: RequestContext, body: EventCreate) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await check_branch(s, ctx, body.branch_id)
            _check_window(body.starts_at, body.ends_at, body.registration_closes_at)
            e = GymEvent(
                gym_id=ctx.tenant_id,
                created_by=ctx.user_id,
                status="draft",
                **body.model_dump(exclude={"publish"}),
            )
            s.add(e)
            await s.flush()
            if body.publish:
                await self._publish(s, ctx, e)
            return (await self._out(s, ctx, [e], None))[0]

    async def update(
        self, ctx: RequestContext, event_id: uuid.UUID, body: EventUpdate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await self._event(s, ctx, event_id, lock=True)
            if e.status == "cancelled":
                raise ConflictError("This event is cancelled", code="EVENT_CANCELLED")
            data = body.model_dump(exclude_unset=True)
            if "branch_id" in data:
                await check_branch(s, ctx, data["branch_id"])
            for key, value in data.items():
                if value is None and key in {"title", "starts_at", "ends_at"}:
                    continue
                setattr(e, key, value)
            _check_window(e.starts_at, e.ends_at, e.registration_closes_at)
            if e.capacity is not None:
                await self._promote(s, ctx, e)
            return (await self._out(s, ctx, [e], None))[0]

    async def publish(self, ctx: RequestContext, event_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await self._event(s, ctx, event_id, lock=True)
            if e.status != "draft":
                raise ConflictError("Only drafts can be published", code="NOT_DRAFT")
            await self._publish(s, ctx, e)
            return (await self._out(s, ctx, [e], None))[0]

    async def _publish(self, s: AsyncSession, ctx: RequestContext, e: GymEvent) -> None:
        e.status = "published"
        await add_system_post(
            s,
            ctx.tenant_id,
            kind="event",
            title=e.title,
            body=e.description or "New event: register in the app.",
            ref_type="event",
            ref_id=e.id,
            branch_id=e.branch_id,
        )
        await audit.record(
            s,
            "event.published",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="event",
            entity_id=e.id,
            ip=ctx.ip,
        )

    async def cancel(self, ctx: RequestContext, event_id: uuid.UUID, reason: str) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await self._event(s, ctx, event_id, lock=True)
            if e.status == "cancelled":
                raise ConflictError("Already cancelled", code="EVENT_CANCELLED")
            e.status, e.cancel_reason = "cancelled", reason
            await hide_system_post(s, ctx.tenant_id, "event", e.id, "Event cancelled")
            await audit.record(
                s,
                "event.cancelled",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="event",
                entity_id=e.id,
                changes={"reason": reason},
                ip=ctx.ip,
            )
            return (await self._out(s, ctx, [e], None))[0]

    async def registrations(self, ctx: RequestContext, event_id: uuid.UUID) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await self._event(s, ctx, event_id)
            rows = (
                (
                    await s.execute(
                        select(EventRegistration, Member)
                        .join(Member, Member.id == EventRegistration.member_id)
                        .where(
                            EventRegistration.gym_id == ctx.tenant_id,
                            EventRegistration.event_id == e.id,
                        )
                        .order_by(EventRegistration.status, EventRegistration.queued_at)
                    )
                )
                .tuples()
                .all()
            )
            return [
                {
                    "id": r.id,
                    "member_id": m.id,
                    "member_name": m.full_name,
                    "member_code": m.member_code,
                    "status": r.status,
                    "queued_at": r.queued_at,
                }
                for r, m in rows
            ]

    async def register_member(
        self, ctx: RequestContext, event_id: uuid.UUID, member_id: uuid.UUID
    ) -> dict[str, Any]:
        """Front desk registers a member (same capacity rules)."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await member_in_gym(s, ctx.tenant_id, member_id)
            e = await self._event(s, ctx, event_id, lock=True)
            await self._register(s, ctx, e, member, staff=True)
            return (await self._out(s, ctx, [e], member))[0]

    async def register_self(self, ctx: RequestContext, event_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            e = await self._event(s, ctx, event_id, lock=True)
            home = member.home_branch_id
            if e.status == "draft" or (e.branch_id and home and e.branch_id != home):
                raise NotFoundError("Event not found")
            await self._register(s, ctx, e, member, staff=False)
            return (await self._out(s, ctx, [e], member))[0]

    async def _register(
        self, s: AsyncSession, ctx: RequestContext, e: GymEvent, member: Member, *, staff: bool
    ) -> None:
        now = utcnow()
        if e.status != "published":
            raise ConflictError(
                "Registration isn't open for this event", code="REGISTRATION_CLOSED"
            )
        if not staff and not _open(e, now):
            raise ConflictError("Registration has closed", code="REGISTRATION_CLOSED")
        if member.status not in ELIGIBLE:
            raise ConflictError(
                "An active membership is needed to register", code="MEMBERSHIP_REQUIRED"
            )
        reg: EventRegistration | None = await s.scalar(
            select(EventRegistration).where(
                EventRegistration.gym_id == ctx.tenant_id,
                EventRegistration.event_id == e.id,
                EventRegistration.member_id == member.id,
            )
        )
        if reg is not None and reg.status in {"registered", "waitlisted", "attended"}:
            raise ConflictError("Already registered", code="ALREADY_REGISTERED")
        status = "registered"
        if e.capacity is not None and await _taken(s, ctx.tenant_id, e.id) >= e.capacity:
            status = "waitlisted"
        if reg is None:
            s.add(
                EventRegistration(
                    gym_id=ctx.tenant_id,
                    event_id=e.id,
                    member_id=member.id,
                    status=status,
                    queued_at=now,
                )
            )
        else:
            reg.status, reg.queued_at = status, now
        await s.flush()

    async def cancel_self(self, ctx: RequestContext, event_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            e = await self._event(s, ctx, event_id, lock=True)
            reg: EventRegistration | None = await s.scalar(
                select(EventRegistration).where(
                    EventRegistration.gym_id == ctx.tenant_id,
                    EventRegistration.event_id == e.id,
                    EventRegistration.member_id == member.id,
                    EventRegistration.status.in_(("registered", "waitlisted")),
                )
            )
            if reg is None:
                raise NotFoundError("You're not registered for this event")
            if e.starts_at <= utcnow():
                raise ConflictError("The event has started", code="EVENT_STARTED")
            reg.status = "cancelled"
            await s.flush()
            await self._promote(s, ctx, e)
            return (await self._out(s, ctx, [e], member))[0]

    async def set_registration(
        self, ctx: RequestContext, event_id: uuid.UUID, registration_id: uuid.UUID, status: str
    ) -> None:
        """Staff: mark attended, or cancel a registration (promotes the waitlist)."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await self._event(s, ctx, event_id, lock=True)
            reg: EventRegistration | None = await s.scalar(
                select(EventRegistration).where(
                    EventRegistration.gym_id == ctx.tenant_id,
                    EventRegistration.event_id == e.id,
                    EventRegistration.id == registration_id,
                )
            )
            if reg is None:
                raise NotFoundError("Registration not found")
            if status == "attended" and reg.status not in {"registered", "attended"}:
                raise ConflictError("Only registered members can be marked attended")
            reg.status = status
            await s.flush()
            await self._promote(s, ctx, e)

    async def _promote(self, s: AsyncSession, ctx: RequestContext, e: GymEvent) -> None:
        if e.status != "published":
            return
        free = None if e.capacity is None else e.capacity - await _taken(s, ctx.tenant_id, e.id)
        q = (
            select(EventRegistration)
            .where(
                EventRegistration.gym_id == ctx.tenant_id,
                EventRegistration.event_id == e.id,
                EventRegistration.status == "waitlisted",
            )
            .order_by(EventRegistration.queued_at)
        )
        if free is not None:
            if free <= 0:
                return
            q = q.limit(free)
        promoted = [reg for reg in await s.scalars(q)]
        if not promoted:
            return
        from app.modules.notifications.service import local_text, notify_member
        from app.modules.tenants.models import Gym

        tz = (await s.get_one(Gym, ctx.tenant_id)).timezone
        for reg in promoted:
            reg.status = "registered"
            await notify_member(
                s,
                gym_id=ctx.tenant_id,
                member_id=reg.member_id,
                type="event.waitlist_promoted",
                variables={"event_title": e.title, "starts_at": local_text(e.starts_at, tz)},
                data={"event_id": str(e.id), "href": "/m/community"},
                dedupe_key=f"waitlist:{reg.id}:{reg.queued_at:%Y%m%d%H%M%S}",
            )


async def _taken(s: AsyncSession, gym_id: uuid.UUID, event_id: uuid.UUID) -> int:
    return int(
        await s.scalar(
            select(func.count()).where(
                EventRegistration.gym_id == gym_id,
                EventRegistration.event_id == event_id,
                EventRegistration.status.in_(("registered", "attended")),
            )
        )
        or 0
    )


def _open(e: GymEvent, now: datetime) -> bool:
    if e.status != "published" or e.starts_at <= now:
        return False
    return e.registration_closes_at is None or e.registration_closes_at > now


def _check_window(starts: datetime, ends: datetime, closes: datetime | None) -> None:
    if ends <= starts:
        raise ValidationFailedError("The event must end after it starts", field="ends_at")
    if closes is not None and closes > starts:
        raise ValidationFailedError(
            "Registration must close before the event starts", field="registration_closes_at"
        )
