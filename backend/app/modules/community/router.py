"""Community API (Phase 13). Staff: ``/gym/community``, ``/gym/notices``, ``/gym/events``,
``/gym/competitions``, ``/gym/achievements``. Members: ``/me/...``. Everything needs the
``community`` plan feature."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.resources import Resources, get_resources
from app.modules.community.achievements import AchievementService, PrivacyService
from app.modules.community.competitions import CompetitionService
from app.modules.community.events import EventService, NoticeService
from app.modules.community.feed import FeedService
from app.modules.community.permissions import COMMUNITY_MANAGE, COMMUNITY_POST, COMMUNITY_READ
from app.modules.community.schemas import (
    AchievementCreate,
    AchievementOut,
    BirthdayOut,
    CommentCreate,
    CommentOut,
    CommunityCancelBody,
    CompetitionCreate,
    CompetitionOut,
    CompetitionUpdate,
    ConsentBody,
    EventCreate,
    EventUpdate,
    FeedOut,
    GymEventOut,
    HideBody,
    LeaderboardOut,
    MyAchievementCreate,
    NoticeCreate,
    NoticeOut,
    NoticeUpdate,
    ParticipantOut,
    PostCreate,
    PostOut,
    PostUpdate,
    PrivacyOut,
    PrivacyUpdate,
    ReactionBody,
    RegisterMemberBody,
    RegistrationOut,
    RegistrationUpdate,
    ReportCreate,
    ReportOut,
    ResolveReport,
    ReviewBody,
    ScoreCreate,
    ScoreOut,
    WallEntry,
)
from app.modules.members.me_router import member_self
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.security.context import RequestContext, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(COMMUNITY_READ))]
Poster = Annotated[RequestContext, Depends(require_permission(COMMUNITY_POST))]
Manager = Annotated[RequestContext, Depends(require_permission(COMMUNITY_MANAGE))]
Member = Annotated[RequestContext, Depends(member_self)]
_feature = [Depends(require_feature(F.COMMUNITY))]

community_router = APIRouter(tags=["community"], dependencies=_feature)
notices_router = APIRouter(tags=["community"], dependencies=_feature)
events_router = APIRouter(tags=["community"], dependencies=_feature)
competitions_router = APIRouter(tags=["community"], dependencies=_feature)
achievements_router = APIRouter(tags=["community"], dependencies=_feature)
me_router = APIRouter(tags=["me"], dependencies=_feature)

# --- feed (staff) --------------------------------------------------------------------------


@community_router.get("/feed", response_model=FeedOut)
async def feed(
    ctx: Reader, res: Res, before: datetime | None = None, include_hidden: bool = False
) -> FeedOut:
    return FeedOut.model_validate(await FeedService(res).feed(ctx, before, include_hidden))


@community_router.post("/posts", response_model=PostOut, status_code=201)
async def create_post(body: PostCreate, ctx: Poster, res: Res) -> PostOut:
    return PostOut.model_validate(await FeedService(res).create_post(ctx, body))


@community_router.patch("/posts/{post_id}", response_model=PostOut)
async def update_post(post_id: uuid.UUID, body: PostUpdate, ctx: Poster, res: Res) -> PostOut:
    return PostOut.model_validate(await FeedService(res).update_post(ctx, post_id, body))


@community_router.post("/posts/{post_id}/hide", response_model=PostOut)
async def hide_post(post_id: uuid.UUID, body: HideBody, ctx: Poster, res: Res) -> PostOut:
    return PostOut.model_validate(
        await FeedService(res).set_hidden(ctx, post_id, True, body.reason)
    )


@community_router.post("/posts/{post_id}/restore", response_model=PostOut)
async def restore_post(post_id: uuid.UUID, ctx: Manager, res: Res) -> PostOut:
    return PostOut.model_validate(await FeedService(res).set_hidden(ctx, post_id, False, None))


@community_router.put("/posts/{post_id}/reaction", response_model=PostOut)
async def staff_react(post_id: uuid.UUID, body: ReactionBody, ctx: Reader, res: Res) -> PostOut:
    return PostOut.model_validate(await FeedService(res).react(ctx, post_id, body.reaction))


@community_router.get("/posts/{post_id}/comments", response_model=list[CommentOut])
async def staff_comments(post_id: uuid.UUID, ctx: Reader, res: Res) -> list[CommentOut]:
    return [CommentOut.model_validate(c) for c in await FeedService(res).comments(ctx, post_id)]


@community_router.post("/posts/{post_id}/comments", response_model=CommentOut, status_code=201)
async def staff_comment(
    post_id: uuid.UUID, body: CommentCreate, ctx: Poster, res: Res
) -> CommentOut:
    return CommentOut.model_validate(await FeedService(res).add_comment(ctx, post_id, body))


@community_router.delete("/comments/{comment_id}", status_code=204)
async def staff_remove_comment(comment_id: uuid.UUID, ctx: Poster, res: Res) -> None:
    await FeedService(res).remove_comment(ctx, comment_id)


@community_router.get("/reports", response_model=list[ReportOut])
async def reports(ctx: Manager, res: Res) -> list[ReportOut]:
    return [ReportOut.model_validate(r) for r in await FeedService(res).open_reports(ctx)]


@community_router.post("/reports/resolve", status_code=204)
async def resolve_report(body: ResolveReport, ctx: Manager, res: Res) -> None:
    await FeedService(res).resolve_report(ctx, body.target_type, body.target_id, body.outcome)


@community_router.get("/wall-of-fame", response_model=list[WallEntry])
async def staff_wall(ctx: Reader, res: Res) -> list[WallEntry]:
    return [WallEntry.model_validate(w) for w in await AchievementService(res).wall(ctx)]


@community_router.get("/birthdays", response_model=list[BirthdayOut])
async def birthdays(
    ctx: Manager, res: Res, days: Annotated[int, Query(ge=0, le=31)] = 7
) -> list[BirthdayOut]:
    return [BirthdayOut.model_validate(b) for b in await PrivacyService(res).birthdays(ctx, days)]


# --- notices -------------------------------------------------------------------------------


@notices_router.get("", response_model=list[NoticeOut])
async def notices(ctx: Reader, res: Res, include_all: bool = True) -> list[NoticeOut]:
    return [
        NoticeOut.model_validate(n) for n in await NoticeService(res).list_all(ctx, include_all)
    ]


@notices_router.post("", response_model=NoticeOut, status_code=201)
async def create_notice(body: NoticeCreate, ctx: Manager, res: Res) -> NoticeOut:
    return NoticeOut.model_validate(await NoticeService(res).create(ctx, body))


@notices_router.patch("/{notice_id}", response_model=NoticeOut)
async def update_notice(
    notice_id: uuid.UUID, body: NoticeUpdate, ctx: Manager, res: Res
) -> NoticeOut:
    return NoticeOut.model_validate(await NoticeService(res).update(ctx, notice_id, body))


@notices_router.post("/{notice_id}/read", status_code=204)
async def staff_read_notice(notice_id: uuid.UUID, ctx: Reader, res: Res) -> None:
    await NoticeService(res).mark_read(ctx, notice_id)


# --- events --------------------------------------------------------------------------------


@events_router.get("", response_model=list[GymEventOut])
async def events(ctx: Reader, res: Res, past: bool = False) -> list[GymEventOut]:
    return [GymEventOut.model_validate(e) for e in await EventService(res).list_all(ctx, past)]


@events_router.post("", response_model=GymEventOut, status_code=201)
async def create_event(body: EventCreate, ctx: Manager, res: Res) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).create(ctx, body))


@events_router.get("/{event_id}", response_model=GymEventOut)
async def get_event(event_id: uuid.UUID, ctx: Reader, res: Res) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).get(ctx, event_id))


@events_router.patch("/{event_id}", response_model=GymEventOut)
async def update_event(
    event_id: uuid.UUID, body: EventUpdate, ctx: Manager, res: Res
) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).update(ctx, event_id, body))


@events_router.post("/{event_id}/publish", response_model=GymEventOut)
async def publish_event(event_id: uuid.UUID, ctx: Manager, res: Res) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).publish(ctx, event_id))


@events_router.post("/{event_id}/cancel", response_model=GymEventOut)
async def cancel_event(
    event_id: uuid.UUID, body: CommunityCancelBody, ctx: Manager, res: Res
) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).cancel(ctx, event_id, body.reason))


@events_router.get("/{event_id}/registrations", response_model=list[RegistrationOut])
async def registrations(event_id: uuid.UUID, ctx: Reader, res: Res) -> list[RegistrationOut]:
    return [
        RegistrationOut.model_validate(r)
        for r in await EventService(res).registrations(ctx, event_id)
    ]


@events_router.post("/{event_id}/registrations", response_model=GymEventOut, status_code=201)
async def register_member(
    event_id: uuid.UUID, body: RegisterMemberBody, ctx: Reader, res: Res
) -> GymEventOut:
    return GymEventOut.model_validate(
        await EventService(res).register_member(ctx, event_id, body.member_id)
    )


@events_router.patch("/{event_id}/registrations/{registration_id}", status_code=204)
async def update_registration(
    event_id: uuid.UUID,
    registration_id: uuid.UUID,
    body: RegistrationUpdate,
    ctx: Reader,
    res: Res,
) -> None:
    await EventService(res).set_registration(ctx, event_id, registration_id, body.status)


# --- competitions --------------------------------------------------------------------------


@competitions_router.get("", response_model=list[CompetitionOut])
async def competitions(ctx: Reader, res: Res) -> list[CompetitionOut]:
    return [CompetitionOut.model_validate(c) for c in await CompetitionService(res).list_all(ctx)]


@competitions_router.post("", response_model=CompetitionOut, status_code=201)
async def create_competition(body: CompetitionCreate, ctx: Manager, res: Res) -> CompetitionOut:
    return CompetitionOut.model_validate(await CompetitionService(res).create(ctx, body))


@competitions_router.patch("/{competition_id}", response_model=CompetitionOut)
async def update_competition(
    competition_id: uuid.UUID, body: CompetitionUpdate, ctx: Manager, res: Res
) -> CompetitionOut:
    return CompetitionOut.model_validate(
        await CompetitionService(res).update(ctx, competition_id, body)
    )


@competitions_router.post("/{competition_id}/publish", response_model=CompetitionOut)
async def publish_competition(competition_id: uuid.UUID, ctx: Manager, res: Res) -> CompetitionOut:
    return CompetitionOut.model_validate(await CompetitionService(res).publish(ctx, competition_id))


@competitions_router.post("/{competition_id}/cancel", response_model=CompetitionOut)
async def cancel_competition(
    competition_id: uuid.UUID, body: CommunityCancelBody, ctx: Manager, res: Res
) -> CompetitionOut:
    return CompetitionOut.model_validate(
        await CompetitionService(res).cancel(ctx, competition_id, body.reason)
    )


@competitions_router.get("/{competition_id}/leaderboard", response_model=LeaderboardOut)
async def leaderboard(competition_id: uuid.UUID, ctx: Reader, res: Res) -> LeaderboardOut:
    return LeaderboardOut.model_validate(
        await CompetitionService(res).leaderboard(ctx, competition_id)
    )


@competitions_router.get("/{competition_id}/participants", response_model=list[ParticipantOut])
async def participants(competition_id: uuid.UUID, ctx: Manager, res: Res) -> list[ParticipantOut]:
    return [
        ParticipantOut.model_validate(p)
        for p in await CompetitionService(res).participants(ctx, competition_id)
    ]


@competitions_router.get("/{competition_id}/scores", response_model=list[ScoreOut])
async def scores(competition_id: uuid.UUID, ctx: Manager, res: Res) -> list[ScoreOut]:
    return [
        ScoreOut.model_validate(x)
        for x in await CompetitionService(res).scores(ctx, competition_id)
    ]


@competitions_router.post("/{competition_id}/scores", response_model=ScoreOut, status_code=201)
async def add_score(
    competition_id: uuid.UUID, body: ScoreCreate, ctx: Manager, res: Res
) -> ScoreOut:
    return ScoreOut.model_validate(
        await CompetitionService(res).add_score(ctx, competition_id, body)
    )


@competitions_router.post("/{competition_id}/scores/{entry_id}/void", status_code=204)
async def void_score(
    competition_id: uuid.UUID, entry_id: uuid.UUID, ctx: Manager, res: Res
) -> None:
    await CompetitionService(res).void_score(ctx, competition_id, entry_id)


# --- achievements --------------------------------------------------------------------------


@achievements_router.get("", response_model=list[AchievementOut])
async def achievements(
    ctx: Reader,
    res: Res,
    state: str | None = None,
    member_id: uuid.UUID | None = None,
) -> list[AchievementOut]:
    return [
        AchievementOut.model_validate(a)
        for a in await AchievementService(res).list_all(ctx, state, member_id)
    ]


@achievements_router.post("", response_model=AchievementOut, status_code=201)
async def create_achievement(body: AchievementCreate, ctx: Manager, res: Res) -> AchievementOut:
    return AchievementOut.model_validate(await AchievementService(res).create(ctx, body))


@achievements_router.post("/{achievement_id}/review", response_model=AchievementOut)
async def review_achievement(
    achievement_id: uuid.UUID, body: ReviewBody, ctx: Manager, res: Res
) -> AchievementOut:
    return AchievementOut.model_validate(
        await AchievementService(res).review(ctx, achievement_id, body.approve, body.note)
    )


@achievements_router.post("/{achievement_id}/remove", response_model=AchievementOut)
async def remove_achievement(achievement_id: uuid.UUID, ctx: Manager, res: Res) -> AchievementOut:
    return AchievementOut.model_validate(await AchievementService(res).remove(ctx, achievement_id))


# --- member app ----------------------------------------------------------------------------


@me_router.get("/community/feed", response_model=FeedOut)
async def my_feed(ctx: Member, res: Res, before: datetime | None = None) -> FeedOut:
    return FeedOut.model_validate(await FeedService(res).feed(ctx, before))


@me_router.put("/community/posts/{post_id}/reaction", response_model=PostOut)
async def my_react(post_id: uuid.UUID, body: ReactionBody, ctx: Member, res: Res) -> PostOut:
    return PostOut.model_validate(await FeedService(res).react(ctx, post_id, body.reaction))


@me_router.get("/community/posts/{post_id}/comments", response_model=list[CommentOut])
async def my_post_comments(post_id: uuid.UUID, ctx: Member, res: Res) -> list[CommentOut]:
    return [CommentOut.model_validate(c) for c in await FeedService(res).comments(ctx, post_id)]


@me_router.post("/community/posts/{post_id}/comments", response_model=CommentOut, status_code=201)
async def my_comment(post_id: uuid.UUID, body: CommentCreate, ctx: Member, res: Res) -> CommentOut:
    return CommentOut.model_validate(await FeedService(res).add_comment(ctx, post_id, body))


@me_router.delete("/community/comments/{comment_id}", status_code=204)
async def my_remove_comment(comment_id: uuid.UUID, ctx: Member, res: Res) -> None:
    await FeedService(res).remove_comment(ctx, comment_id)


@me_router.post("/community/reports", status_code=204)
async def my_report(body: ReportCreate, ctx: Member, res: Res) -> None:
    await FeedService(res).report(ctx, body)


@me_router.get("/community/wall-of-fame", response_model=list[WallEntry])
async def my_wall(ctx: Member, res: Res) -> list[WallEntry]:
    return [WallEntry.model_validate(w) for w in await AchievementService(res).wall(ctx)]


@me_router.get("/notices", response_model=list[NoticeOut])
async def my_notices(ctx: Member, res: Res) -> list[NoticeOut]:
    return [NoticeOut.model_validate(n) for n in await NoticeService(res).list_all(ctx, False)]


@me_router.post("/notices/{notice_id}/read", status_code=204)
async def my_read_notice(notice_id: uuid.UUID, ctx: Member, res: Res) -> None:
    await NoticeService(res).mark_read(ctx, notice_id)


@me_router.get("/events", response_model=list[GymEventOut])
async def my_events(ctx: Member, res: Res, past: bool = False) -> list[GymEventOut]:
    return [GymEventOut.model_validate(e) for e in await EventService(res).list_all(ctx, past)]


@me_router.post("/events/{event_id}/register", response_model=GymEventOut)
async def my_register(event_id: uuid.UUID, ctx: Member, res: Res) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).register_self(ctx, event_id))


@me_router.post("/events/{event_id}/cancel", response_model=GymEventOut)
async def my_cancel(event_id: uuid.UUID, ctx: Member, res: Res) -> GymEventOut:
    return GymEventOut.model_validate(await EventService(res).cancel_self(ctx, event_id))


@me_router.get("/competitions", response_model=list[CompetitionOut])
async def my_competitions(ctx: Member, res: Res) -> list[CompetitionOut]:
    return [CompetitionOut.model_validate(c) for c in await CompetitionService(res).list_all(ctx)]


@me_router.post("/competitions/{competition_id}/join", response_model=CompetitionOut)
async def my_join(competition_id: uuid.UUID, ctx: Member, res: Res) -> CompetitionOut:
    return CompetitionOut.model_validate(
        await CompetitionService(res).join(ctx, competition_id, True)
    )


@me_router.post("/competitions/{competition_id}/leave", response_model=CompetitionOut)
async def my_leave(competition_id: uuid.UUID, ctx: Member, res: Res) -> CompetitionOut:
    return CompetitionOut.model_validate(
        await CompetitionService(res).join(ctx, competition_id, False)
    )


@me_router.get("/competitions/{competition_id}/leaderboard", response_model=LeaderboardOut)
async def my_leaderboard(competition_id: uuid.UUID, ctx: Member, res: Res) -> LeaderboardOut:
    return LeaderboardOut.model_validate(
        await CompetitionService(res).leaderboard(ctx, competition_id)
    )


@me_router.get("/achievements", response_model=list[AchievementOut])
async def my_achievements(ctx: Member, res: Res) -> list[AchievementOut]:
    return [AchievementOut.model_validate(a) for a in await AchievementService(res).mine(ctx)]


@me_router.post("/achievements", response_model=AchievementOut, status_code=201)
async def submit_achievement(body: MyAchievementCreate, ctx: Member, res: Res) -> AchievementOut:
    return AchievementOut.model_validate(await AchievementService(res).submit(ctx, body))


@me_router.post("/achievements/{achievement_id}/consent", response_model=AchievementOut)
async def achievement_consent(
    achievement_id: uuid.UUID, body: ConsentBody, ctx: Member, res: Res
) -> AchievementOut:
    return AchievementOut.model_validate(
        await AchievementService(res).set_consent(ctx, achievement_id, body.consent)
    )


@me_router.get("/privacy", response_model=PrivacyOut)
async def my_privacy(ctx: Member, res: Res) -> PrivacyOut:
    return PrivacyOut.model_validate(await PrivacyService(res).get(ctx))


@me_router.patch("/privacy", response_model=PrivacyOut)
async def update_privacy(body: PrivacyUpdate, ctx: Member, res: Res) -> PrivacyOut:
    return PrivacyOut.model_validate(await PrivacyService(res).update(ctx, body))
