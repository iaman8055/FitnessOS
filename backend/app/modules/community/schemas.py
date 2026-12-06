import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas import StrictModel

Reaction = Literal["like", "clap", "fire", "strong"]
PostKind = Literal["announcement", "trainer_post", "achievement", "event", "competition"]
NoticeCategory = Literal["general", "schedule", "holiday", "maintenance", "policy", "offer"]
Metric = Literal["attendance_days", "workout_sessions", "manual"]
Aggregation = Literal["sum", "max", "min"]
AchievementCategory = Literal["milestone", "attendance", "transformation", "competition", "other"]

# --- people & privacy ----------------------------------------------------------------------


class AuthorOut(BaseModel):
    name: str
    role: Literal["staff", "trainer", "member", "gym"]


class PrivacyOut(BaseModel):
    show_birthday: bool
    show_in_leaderboards: bool


class PrivacyUpdate(StrictModel):
    show_birthday: bool | None = None
    show_in_leaderboards: bool | None = None


# --- feed ----------------------------------------------------------------------------------


class PostCreate(StrictModel):
    kind: Literal["announcement", "trainer_post"] = "announcement"
    title: str | None = Field(default=None, max_length=120)
    body: str = Field(min_length=1, max_length=5000)
    branch_id: uuid.UUID | None = None
    pinned: bool = False
    allow_comments: bool = True


class PostUpdate(StrictModel):
    title: str | None = Field(default=None, max_length=120)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    pinned: bool | None = None
    allow_comments: bool | None = None


class PostOut(BaseModel):
    id: uuid.UUID
    kind: PostKind
    title: str | None
    body: str
    author: AuthorOut
    branch_id: uuid.UUID | None
    branch_name: str | None
    ref_type: str | None
    ref_id: uuid.UUID | None
    status: Literal["published", "hidden"]
    hidden_reason: str | None
    pinned: bool
    allow_comments: bool
    published_at: datetime
    reactions: dict[str, int]
    my_reaction: Reaction | None
    comment_count: int
    is_mine: bool


class FeedOut(BaseModel):
    items: list[PostOut]
    next_before: datetime | None
    birthdays_today: list[str]


class ReactionBody(StrictModel):
    reaction: Reaction | None


class CommentCreate(StrictModel):
    body: str = Field(min_length=1, max_length=1000)


class CommentOut(BaseModel):
    id: uuid.UUID
    post_id: uuid.UUID
    author: AuthorOut
    body: str
    status: Literal["visible", "hidden", "deleted"]
    created_at: datetime
    is_mine: bool


class ReportCreate(StrictModel):
    target_type: Literal["post", "comment"]
    target_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=300)


class ReportOut(BaseModel):
    id: uuid.UUID
    target_type: Literal["post", "comment"]
    target_id: uuid.UUID
    post_id: uuid.UUID | None
    excerpt: str
    target_status: str
    reason: str
    reports: int
    created_at: datetime


class ResolveReport(StrictModel):
    target_type: Literal["post", "comment"]
    target_id: uuid.UUID
    outcome: Literal["hidden", "kept"]


class RegistrationUpdate(StrictModel):
    status: Literal["registered", "attended", "cancelled"]


class ConsentBody(StrictModel):
    consent: bool


class HideBody(StrictModel):
    reason: str = Field(min_length=3, max_length=200)


# --- notices -------------------------------------------------------------------------------


class NoticeCreate(StrictModel):
    title: str = Field(min_length=2, max_length=120)
    body: str = Field(min_length=1, max_length=5000)
    category: NoticeCategory = "general"
    priority: Literal["normal", "important"] = "normal"
    branch_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    publish: bool = False
    publish_at: datetime | None = None
    expires_at: datetime | None = None


class NoticeUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=120)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    category: NoticeCategory | None = None
    priority: Literal["normal", "important"] | None = None
    branch_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    publish_at: datetime | None = None
    expires_at: datetime | None = None
    status: Literal["draft", "published", "archived"] | None = None


class NoticeOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    category: NoticeCategory
    priority: Literal["normal", "important"]
    branch_ids: list[uuid.UUID]
    status: Literal["draft", "published", "archived"]
    publish_at: datetime
    expires_at: datetime | None
    created_at: datetime
    read_count: int | None
    is_read: bool | None
    live: bool


# --- events --------------------------------------------------------------------------------


class EventFields(StrictModel):
    description: str | None = Field(default=None, max_length=5000)
    branch_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=200)
    capacity: int | None = Field(default=None, ge=1, le=10000)
    registration_closes_at: datetime | None = None


class EventCreate(EventFields):
    title: str = Field(min_length=2, max_length=120)
    starts_at: datetime
    ends_at: datetime
    publish: bool = False

    @model_validator(mode="after")
    def _window(self) -> "EventCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("The event must end after it starts")
        return self


class EventUpdate(EventFields):
    title: str | None = Field(default=None, min_length=2, max_length=120)
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class GymEventOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    branch_id: uuid.UUID | None
    branch_name: str | None
    location: str | None
    starts_at: datetime
    ends_at: datetime
    capacity: int | None
    registration_closes_at: datetime | None
    status: Literal["draft", "published", "cancelled"]
    cancel_reason: str | None
    registered: int
    waitlisted: int
    attended: int
    spots_left: int | None
    registration_open: bool
    my_status: Literal["registered", "waitlisted", "cancelled", "attended"] | None
    my_waitlist_position: int | None


class RegistrationOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    member_code: str
    status: Literal["registered", "waitlisted", "cancelled", "attended"]
    queued_at: datetime


class CommunityCancelBody(StrictModel):
    reason: str = Field(min_length=3, max_length=200)


class RegisterMemberBody(StrictModel):
    member_id: uuid.UUID


# --- competitions --------------------------------------------------------------------------


class CompetitionFields(StrictModel):
    description: str | None = Field(default=None, max_length=5000)
    rules: str | None = Field(default=None, max_length=5000)
    branch_id: uuid.UUID | None = None
    unit: str | None = Field(default=None, max_length=20)


class CompetitionCreate(CompetitionFields):
    title: str = Field(min_length=2, max_length=120)
    metric: Metric
    aggregation: Aggregation = "sum"
    starts_on: date
    ends_on: date
    publish: bool = False

    @model_validator(mode="after")
    def _window(self) -> "CompetitionCreate":
        if self.ends_on < self.starts_on:
            raise ValueError("The competition must end on or after its start date")
        return self


class CompetitionUpdate(CompetitionFields):
    title: str | None = Field(default=None, min_length=2, max_length=120)
    starts_on: date | None = None
    ends_on: date | None = None


class CompetitionOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    rules: str | None
    metric: Metric
    metric_label: str
    unit: str | None
    aggregation: Aggregation
    branch_id: uuid.UUID | None
    branch_name: str | None
    starts_on: date
    ends_on: date
    status: Literal["draft", "published", "cancelled"]
    phase: Literal["upcoming", "running", "finished", "draft", "cancelled"]
    participants: int
    joined: bool | None


class LeaderRow(BaseModel):
    rank: int
    name: str
    score: float
    is_me: bool


class LeaderboardOut(BaseModel):
    competition_id: uuid.UUID
    metric_label: str
    unit: str | None
    lower_is_better: bool
    rows: list[LeaderRow]
    hidden_participants: int
    my_score: float | None
    my_rank: int | None
    my_hidden: bool
    as_of: date
    note: str


class ParticipantOut(BaseModel):
    member_id: uuid.UUID
    member_name: str
    member_code: str
    score: float | None
    in_leaderboard: bool
    withdrawn_at: datetime | None
    joined_at: datetime


class ScoreCreate(StrictModel):
    member_id: uuid.UUID
    value: float = Field(ge=-1_000_000, le=1_000_000)
    recorded_on: date
    note: str | None = Field(default=None, max_length=200)


class ScoreOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    value: float
    recorded_on: date
    note: str | None
    created_at: datetime
    voided_at: datetime | None


# --- achievements --------------------------------------------------------------------------


class AchievementCreate(StrictModel):
    member_id: uuid.UUID
    title: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    category: AchievementCategory = "milestone"
    achieved_on: date


class MyAchievementCreate(StrictModel):
    title: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    category: AchievementCategory = "milestone"
    achieved_on: date
    consent: bool


class ReviewBody(StrictModel):
    approve: bool
    note: str | None = Field(default=None, max_length=200)


class AchievementOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    title: str
    description: str | None
    category: AchievementCategory
    achieved_on: date
    submitted_by_member: bool
    approval_status: Literal["pending", "approved", "rejected"]
    review_note: str | None
    consent_at: datetime | None
    withdrawn_at: datetime | None
    public: bool
    state: Literal["awaiting_approval", "awaiting_consent", "public", "rejected", "withdrawn"]
    created_at: datetime


class WallEntry(BaseModel):
    id: uuid.UUID
    name: str
    title: str
    description: str | None
    category: AchievementCategory
    achieved_on: date


class BirthdayOut(BaseModel):
    member_id: uuid.UUID
    member_name: str
    day: int
    month: int
    in_days: int
    shared: bool
