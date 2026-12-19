"""Feed: staff and trainer posts, system posts for events/competitions/achievements, reactions,
comments, reports and moderation. Members react, comment and report; they don't create posts
(ADR-037)."""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.community.common import (
    GYM_AUTHOR,
    Viewer,
    authors,
    branch_names,
    check_branch,
    display_name,
    privacy_map,
    shows_birthday,
    viewer,
)
from app.modules.community.models import (
    CommunityPost,
    ContentReport,
    PostComment,
    PostReaction,
)
from app.modules.community.permissions import COMMUNITY_MANAGE
from app.modules.community.schemas import (
    CommentCreate,
    PostCreate,
    PostUpdate,
    ReportCreate,
)
from app.modules.members.models import Member
from app.modules.tenants.models import Gym
from app.security.context import RequestContext

PAGE = 20


async def add_system_post(
    s: AsyncSession,
    gym_id: uuid.UUID,
    *,
    kind: str,
    title: str,
    body: str,
    ref_type: str,
    ref_id: uuid.UUID,
    branch_id: uuid.UUID | None = None,
) -> None:
    """Post for a published event/competition/public achievement (once per ref)."""
    existing: CommunityPost | None = await s.scalar(
        select(CommunityPost).where(
            CommunityPost.gym_id == gym_id,
            CommunityPost.ref_type == ref_type,
            CommunityPost.ref_id == ref_id,
        )
    )
    if existing is not None:
        if existing.status == "hidden" and existing.hidden_by is None:
            existing.status, existing.hidden_reason = "published", None
        return
    s.add(
        CommunityPost(
            gym_id=gym_id,
            kind=kind,
            title=title,
            body=body,
            ref_type=ref_type,
            ref_id=ref_id,
            branch_id=branch_id,
            published_at=utcnow(),
        )
    )


async def hide_system_post(
    s: AsyncSession, gym_id: uuid.UUID, ref_type: str, ref_id: uuid.UUID, reason: str
) -> None:
    post: CommunityPost | None = await s.scalar(
        select(CommunityPost).where(
            CommunityPost.gym_id == gym_id,
            CommunityPost.ref_type == ref_type,
            CommunityPost.ref_id == ref_id,
        )
    )
    if post is not None and post.status == "published":
        post.status, post.hidden_reason = "hidden", reason


class FeedService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _post(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        v: Viewer,
        post_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> CommunityPost:
        q = select(CommunityPost).where(
            CommunityPost.gym_id == ctx.tenant_id, CommunityPost.id == post_id
        )
        if lock:
            q = q.with_for_update()
        post: CommunityPost | None = await s.scalar(q)
        if post is None or not v.sees_branch(post.branch_id, ctx.branch_scope):
            raise NotFoundError("Post not found")
        if not v.staff and (post.status != "published" or post.published_at > utcnow()):
            raise NotFoundError("Post not found")
        return post

    async def _out(
        self, s: AsyncSession, ctx: RequestContext, v: Viewer, posts: list[CommunityPost]
    ) -> list[dict[str, Any]]:
        if not posts:
            return []
        ids = [p.id for p in posts]
        counts: dict[uuid.UUID, dict[str, int]] = {}
        for pid, reaction, n in (
            (
                await s.execute(
                    select(PostReaction.post_id, PostReaction.reaction, func.count())
                    .where(PostReaction.gym_id == ctx.tenant_id, PostReaction.post_id.in_(ids))
                    .group_by(PostReaction.post_id, PostReaction.reaction)
                )
            )
            .tuples()
            .all()
        ):
            counts.setdefault(pid, {})[reaction] = int(n)
        mine = dict(
            (
                await s.execute(
                    select(PostReaction.post_id, PostReaction.reaction).where(
                        PostReaction.gym_id == ctx.tenant_id,
                        PostReaction.post_id.in_(ids),
                        PostReaction.gym_user_id == v.gym_user_id,
                    )
                )
            )
            .tuples()
            .all()
        )
        comments = dict(
            (
                await s.execute(
                    select(PostComment.post_id, func.count())
                    .where(
                        PostComment.gym_id == ctx.tenant_id,
                        PostComment.post_id.in_(ids),
                        PostComment.status == "visible",
                    )
                    .group_by(PostComment.post_id)
                )
            )
            .tuples()
            .all()
        )
        people = await authors(s, ctx.tenant_id, [p.author_gym_user_id for p in posts])
        branches = await branch_names(s, ctx.tenant_id)
        return [
            {
                "id": p.id,
                "kind": p.kind,
                "title": p.title,
                "body": p.body,
                "author": people.get(p.author_gym_user_id, GYM_AUTHOR)
                if p.author_gym_user_id
                else GYM_AUTHOR,
                "branch_id": p.branch_id,
                "branch_name": branches.get(p.branch_id) if p.branch_id else None,
                "ref_type": p.ref_type,
                "ref_id": p.ref_id,
                "status": p.status,
                "hidden_reason": p.hidden_reason if v.staff else None,
                "pinned": p.pinned,
                "allow_comments": p.allow_comments,
                "published_at": p.published_at,
                "reactions": counts.get(p.id, {}),
                "my_reaction": mine.get(p.id),
                "comment_count": int(comments.get(p.id, 0)),
                "is_mine": p.author_gym_user_id == v.gym_user_id,
            }
            for p in posts
        ]

    async def feed(
        self, ctx: RequestContext, before: datetime | None, include_hidden: bool = False
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            q = select(CommunityPost).where(
                CommunityPost.gym_id == ctx.tenant_id, CommunityPost.published_at <= utcnow()
            )
            if not (v.staff and include_hidden):
                q = q.where(CommunityPost.status == "published")
            if v.member is not None:
                home = v.member.home_branch_id
                if home is not None:
                    q = q.where(
                        or_(CommunityPost.branch_id.is_(None), CommunityPost.branch_id == home)
                    )
            elif ctx.branch_scope is not None:
                q = q.where(
                    or_(
                        CommunityPost.branch_id.is_(None),
                        CommunityPost.branch_id.in_(ctx.branch_scope),
                    )
                )
            pinned: list[CommunityPost] = []
            if before is None:
                pinned = list(
                    await s.scalars(
                        q.where(CommunityPost.pinned.is_(True)).order_by(
                            CommunityPost.published_at.desc()
                        )
                    )
                )
            rest_q = q.where(CommunityPost.pinned.is_(False))
            if before is not None:
                rest_q = rest_q.where(CommunityPost.published_at < before)
            rest = list(
                await s.scalars(rest_q.order_by(CommunityPost.published_at.desc()).limit(PAGE + 1))
            )
            more = len(rest) > PAGE
            rest = rest[:PAGE]
            items = await self._out(s, ctx, v, pinned + rest)
            birthdays = await self._birthdays_today(s, ctx.tenant_id) if before is None else []
            return {
                "items": items,
                "next_before": rest[-1].published_at if more and rest else None,
                "birthdays_today": birthdays,
            }

    @staticmethod
    async def _birthdays_today(s: AsyncSession, gym_id: uuid.UUID) -> list[str]:
        """Only members who opted in; day + month only, never age (SECURITY.md §9)."""
        gym = await s.get_one(Gym, gym_id)
        today = local_today(gym.timezone)
        pairs = [(today.month, today.day)]
        if today.month == 2 and today.day == 28 and not _leap(today.year):
            pairs.append((2, 29))  # 29 Feb birthdays are shown on 28 Feb in other years
        rows = list(
            (
                await s.execute(
                    select(Member.id, Member.first_name, Member.last_name).where(
                        Member.gym_id == gym_id,
                        Member.deleted_at.is_(None),
                        Member.status.in_(("active", "grace", "frozen")),
                        or_(
                            *[
                                and_(
                                    func.extract("month", Member.date_of_birth) == m,
                                    func.extract("day", Member.date_of_birth) == d,
                                )
                                for m, d in pairs
                            ]
                        ),
                    )
                )
            )
            .tuples()
            .all()
        )
        privacy = await privacy_map(s, gym_id, [r[0] for r in rows])
        return sorted(
            display_name(f, last) for mid, f, last in rows if shows_birthday(privacy.get(mid))
        )

    async def create_post(self, ctx: RequestContext, body: PostCreate) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            await check_branch(s, ctx, body.branch_id)
            manager = ctx.has(COMMUNITY_MANAGE)
            post = CommunityPost(
                gym_id=ctx.tenant_id,
                kind=body.kind if manager else "trainer_post",
                title=body.title,
                body=body.body,
                branch_id=body.branch_id,
                author_gym_user_id=ctx.gym_user_id,
                pinned=body.pinned and manager,
                allow_comments=body.allow_comments,
                published_at=utcnow(),
            )
            s.add(post)
            await s.flush()
            return (await self._out(s, ctx, v, [post]))[0]

    async def update_post(
        self, ctx: RequestContext, post_id: uuid.UUID, body: PostUpdate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            post = await self._post(s, ctx, v, post_id, lock=True)
            manager = ctx.has(COMMUNITY_MANAGE)
            if post.author_gym_user_id != ctx.gym_user_id and not manager:
                raise ForbiddenError("You can only edit your own posts")
            if post.ref_type is not None and (body.body is not None or body.title is not None):
                raise ValidationFailedError("Automatic posts can't be edited; edit the source")
            if body.title is not None:
                post.title = body.title or None
            if body.body is not None:
                post.body = body.body
            if body.allow_comments is not None:
                post.allow_comments = body.allow_comments
            if body.pinned is not None:
                if not manager:
                    raise ForbiddenError("Only managers can pin posts")
                post.pinned = body.pinned
            return (await self._out(s, ctx, v, [post]))[0]

    async def set_hidden(
        self, ctx: RequestContext, post_id: uuid.UUID, hidden: bool, reason: str | None
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            post = await self._post(s, ctx, v, post_id, lock=True)
            own = post.author_gym_user_id == ctx.gym_user_id
            if not (own or ctx.has(COMMUNITY_MANAGE)):
                raise ForbiddenError("You can only remove your own posts")
            post.status = "hidden" if hidden else "published"
            post.hidden_reason = reason if hidden else None
            post.hidden_by = ctx.user_id if hidden else None
            if hidden:
                await _resolve_reports(s, ctx, "post", post.id, "hidden")
            await audit.record(
                s,
                "community.post_hidden" if hidden else "community.post_restored",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="community_post",
                entity_id=post.id,
                changes={"reason": reason} if reason else None,
                ip=ctx.ip,
            )
            return (await self._out(s, ctx, v, [post]))[0]

    async def react(
        self, ctx: RequestContext, post_id: uuid.UUID, reaction: str | None
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            post = await self._post(s, ctx, v, post_id)
            existing: PostReaction | None = await s.scalar(
                select(PostReaction).where(
                    PostReaction.gym_id == ctx.tenant_id,
                    PostReaction.post_id == post.id,
                    PostReaction.gym_user_id == v.gym_user_id,
                )
            )
            if reaction is None:
                if existing is not None:
                    await s.delete(existing)
            elif existing is not None:
                existing.reaction = reaction
            else:
                await s.execute(
                    insert(PostReaction)
                    .values(
                        id=uuid.uuid4(),
                        gym_id=ctx.tenant_id,
                        post_id=post.id,
                        gym_user_id=v.gym_user_id,
                        reaction=reaction,
                    )
                    .on_conflict_do_nothing()
                )
            await s.flush()
            return (await self._out(s, ctx, v, [post]))[0]

    async def comments(self, ctx: RequestContext, post_id: uuid.UUID) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            post = await self._post(s, ctx, v, post_id)
            q = select(PostComment).where(
                PostComment.gym_id == ctx.tenant_id, PostComment.post_id == post.id
            )
            if not v.staff:
                q = q.where(PostComment.status == "visible")
            rows = list(await s.scalars(q.order_by(PostComment.created_at).limit(200)))
            return await self._comments_out(s, ctx, v, rows)

    async def _comments_out(
        self, s: AsyncSession, ctx: RequestContext, v: Viewer, rows: list[PostComment]
    ) -> list[dict[str, Any]]:
        people = await authors(s, ctx.tenant_id, [c.author_gym_user_id for c in rows])
        return [
            {
                "id": c.id,
                "post_id": c.post_id,
                "author": people.get(
                    c.author_gym_user_id, {"name": "Former member", "role": "member"}
                ),
                "body": c.body if c.status == "visible" or v.staff else "",
                "status": c.status,
                "created_at": c.created_at,
                "is_mine": c.author_gym_user_id == v.gym_user_id,
            }
            for c in rows
        ]

    async def add_comment(
        self, ctx: RequestContext, post_id: uuid.UUID, body: CommentCreate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            post = await self._post(s, ctx, v, post_id)
            if not post.allow_comments or post.status != "published":
                raise ConflictError("Comments are turned off for this post", code="COMMENTS_CLOSED")
            recent = int(
                await s.scalar(
                    select(func.count()).where(
                        PostComment.gym_id == ctx.tenant_id,
                        PostComment.author_gym_user_id == v.gym_user_id,
                        PostComment.created_at > utcnow() - timedelta(minutes=1),
                    )
                )
                or 0
            )
            if recent >= 5:
                raise ConflictError("You're commenting too fast. Wait a minute.", code="SLOW_DOWN")
            comment = PostComment(
                gym_id=ctx.tenant_id,
                post_id=post.id,
                author_gym_user_id=v.gym_user_id,
                body=body.body,
            )
            s.add(comment)
            await s.flush()
            await s.refresh(comment)
            return (await self._comments_out(s, ctx, v, [comment]))[0]

    async def remove_comment(self, ctx: RequestContext, comment_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            c: PostComment | None = await s.scalar(
                select(PostComment)
                .where(PostComment.gym_id == ctx.tenant_id, PostComment.id == comment_id)
                .with_for_update()
            )
            if c is None:
                raise NotFoundError("Comment not found")
            if c.author_gym_user_id == v.gym_user_id:
                c.status = "deleted"
                return
            if not (v.staff and ctx.has(COMMUNITY_MANAGE)):
                raise NotFoundError("Comment not found")
            c.status, c.hidden_by = "hidden", ctx.user_id
            await _resolve_reports(s, ctx, "comment", c.id, "hidden")
            await audit.record(
                s,
                "community.comment_hidden",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="post_comment",
                entity_id=c.id,
                ip=ctx.ip,
            )

    async def report(self, ctx: RequestContext, body: ReportCreate) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            if body.target_type == "post":
                await self._post(s, ctx, v, body.target_id)
            else:
                c = await s.scalar(
                    select(PostComment).where(
                        PostComment.gym_id == ctx.tenant_id, PostComment.id == body.target_id
                    )
                )
                if c is None or c.status != "visible":
                    raise NotFoundError("Comment not found")
                await self._post(s, ctx, v, c.post_id)
            await s.execute(
                insert(ContentReport)
                .values(
                    id=uuid.uuid4(),
                    gym_id=ctx.tenant_id,
                    target_type=body.target_type,
                    target_id=body.target_id,
                    reporter_gym_user_id=v.gym_user_id,
                    reason=body.reason,
                )
                .on_conflict_do_nothing()
            )

    async def open_reports(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            rows = (
                (
                    await s.execute(
                        select(
                            ContentReport.target_type,
                            ContentReport.target_id,
                            func.count(),
                            func.min(ContentReport.created_at),
                            func.min(cast(ContentReport.id, String)),
                            func.string_agg(ContentReport.reason, " · "),
                        )
                        .where(
                            ContentReport.gym_id == ctx.tenant_id,
                            ContentReport.resolved_at.is_(None),
                        )
                        .group_by(ContentReport.target_type, ContentReport.target_id)
                        .order_by(func.count().desc(), func.min(ContentReport.created_at))
                        .limit(100)
                    )
                )
                .tuples()
                .all()
            )
            out = []
            for ttype, tid, n, first, rid, reasons in rows:
                if ttype == "post":
                    post = await s.get(CommunityPost, tid)
                    excerpt = (post.title or post.body)[:160] if post else ""
                    status, post_id = (post.status if post else "missing"), tid
                else:
                    c = await s.get(PostComment, tid)
                    excerpt = c.body[:160] if c else ""
                    status = c.status if c else "missing"
                    post_id = c.post_id if c else None
                out.append(
                    {
                        "id": uuid.UUID(rid),
                        "target_type": ttype,
                        "target_id": tid,
                        "post_id": post_id,
                        "excerpt": excerpt,
                        "target_status": status,
                        "reason": reasons[:300],
                        "reports": int(n),
                        "created_at": first,
                    }
                )
            return out

    async def resolve_report(
        self, ctx: RequestContext, target_type: str, target_id: uuid.UUID, outcome: str
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if outcome == "hidden":
                if target_type == "post":
                    post = await s.get(CommunityPost, target_id)
                    if post is not None and post.gym_id == ctx.tenant_id:
                        post.status, post.hidden_reason = "hidden", "Removed after a report"
                        post.hidden_by = ctx.user_id
                else:
                    c = await s.get(PostComment, target_id)
                    if c is not None and c.gym_id == ctx.tenant_id:
                        c.status, c.hidden_by = "hidden", ctx.user_id
            n = await _resolve_reports(s, ctx, target_type, target_id, outcome)
            if not n:
                raise NotFoundError("No open reports for this item")
            await audit.record(
                s,
                "community.report_resolved",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type=f"community_{target_type}",
                entity_id=target_id,
                changes={"outcome": outcome},
                ip=ctx.ip,
            )


async def _resolve_reports(
    s: AsyncSession, ctx: RequestContext, target_type: str, target_id: uuid.UUID, outcome: str
) -> int:
    reports = list(
        await s.scalars(
            select(ContentReport).where(
                ContentReport.gym_id == ctx.tenant_id,
                ContentReport.target_type == target_type,
                ContentReport.target_id == target_id,
                ContentReport.resolved_at.is_(None),
            )
        )
    )
    now = utcnow()
    for r in reports:
        r.resolved_at, r.resolved_by, r.outcome = now, ctx.user_id, outcome
    return len(reports)


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
