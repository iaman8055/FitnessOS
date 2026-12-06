import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.core.errors import ValidationFailedError
from app.core.resources import Resources, get_resources
from app.modules.members.models import MemberNote
from app.modules.members.permissions import MEMBERS_READ_ASSIGNED
from app.modules.members.schemas import (
    EmergencyContact,
    MemberStatusLiteral,
    NoteOut,
    TermBrief,
    term_brief,
)
from app.modules.trainers.permissions import TRAINERS_MANAGE, TRAINERS_READ, TRAINERS_WORKSPACE
from app.modules.trainers.service import (
    ClientRow,
    SessionRow,
    TrainerRow,
    TrainerService,
    member_trainers,
)
from app.schemas import StrictModel
from app.security.context import RequestContext, require_any_permission, require_permission

trainers_router = APIRouter(tags=["trainers"])
assignments_router = APIRouter(tags=["trainers"])
sessions_router = APIRouter(tags=["pt-sessions"])
workspace_router = APIRouter(tags=["trainer-workspace"])

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(TRAINERS_READ))]
Manager = Annotated[RequestContext, Depends(require_permission(TRAINERS_MANAGE))]
ManagerOrSelf = Annotated[
    RequestContext, Depends(require_any_permission(TRAINERS_MANAGE, TRAINERS_WORKSPACE))
]
Workspace = Annotated[RequestContext, Depends(require_permission(TRAINERS_WORKSPACE))]
AssignedReader = Annotated[RequestContext, Depends(require_permission(MEMBERS_READ_ASSIGNED))]


# --- schemas -------------------------------------------------------------------------------


class Certification(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    issuer: str | None = Field(default=None, max_length=120)
    year: int | None = Field(default=None, ge=1970, le=2100)


class TrainerProfileUpdate(StrictModel):
    bio: str | None = Field(default=None, max_length=2000)
    specializations: list[str] | None = Field(default=None, max_length=15)
    certifications: list[Certification] | None = Field(default=None, max_length=20)
    branch_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    accepting_clients: bool | None = None


class TrainerOut(BaseModel):
    gym_user_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    status: str
    bio: str | None
    specializations: list[str]
    certifications: list[Certification]
    branch_ids: list[uuid.UUID] | None
    accepting_clients: bool
    primary_clients: int
    secondary_clients: int
    sessions_next_7_days: int

    @classmethod
    def of(cls, r: TrainerRow) -> "TrainerOut":
        p = r.profile
        return cls(
            gym_user_id=r.gym_user.id,
            user_id=r.user.id,
            full_name=r.user.full_name,
            email=r.user.email,
            phone=r.user.phone,
            status=r.gym_user.status,
            bio=p.bio if p else None,
            specializations=list(p.specializations) if p else [],
            certifications=[
                Certification.model_validate(c) for c in (p.certifications if p else [])
            ],
            branch_ids=list(p.branch_ids) if p and p.branch_ids is not None else None,
            accepting_clients=p.accepting_clients if p else True,
            primary_clients=r.primary_clients,
            secondary_clients=r.secondary_clients,
            sessions_next_7_days=r.sessions_next_7_days,
        )


class ClientOut(BaseModel):
    assignment_id: uuid.UUID
    role: Literal["primary", "secondary"]
    since: date
    member_id: uuid.UUID
    member_code: str
    full_name: str
    phone: str | None
    status: MemberStatusLiteral
    current_term: TermBrief | None

    @classmethod
    def of(cls, c: ClientRow) -> "ClientOut":
        return cls(
            assignment_id=c.assignment.id,
            role=c.assignment.role,
            since=c.assignment.starts_on,
            member_id=c.member.id,
            member_code=c.member.member_code,
            full_name=c.member.full_name,
            phone=c.member.phone,
            status=c.member.status,
            current_term=term_brief(c.current),
        )


class TrainerDetailOut(TrainerOut):
    clients: list[ClientOut]


class AssignBody(StrictModel):
    member_id: uuid.UUID
    role: Literal["primary", "secondary"] = "primary"


class EndAssignmentBody(StrictModel):
    reason: str | None = Field(default=None, max_length=200)


class AssignmentOut(BaseModel):
    id: uuid.UUID
    trainer_gym_user_id: uuid.UUID
    member_id: uuid.UUID
    role: Literal["primary", "secondary"]
    starts_on: date
    ends_on: date | None


PtSessionStatus = Literal["scheduled", "completed", "cancelled", "no_show"]


class PtSessionOut(BaseModel):
    id: uuid.UUID
    trainer_gym_user_id: uuid.UUID
    trainer_name: str
    member_id: uuid.UUID
    member_name: str
    member_code: str
    starts_at: datetime
    ends_at: datetime
    status: PtSessionStatus
    notes: str | None

    @classmethod
    def of(cls, r: SessionRow) -> "PtSessionOut":
        x = r.session
        return cls(
            id=x.id,
            trainer_gym_user_id=x.trainer_gym_user_id,
            trainer_name=r.trainer_name,
            member_id=x.member_id,
            member_name=r.member_name,
            member_code=r.member_code,
            starts_at=x.starts_at,
            ends_at=x.ends_at,
            status=x.status,
            notes=x.notes,
        )


class PtSessionCreate(StrictModel):
    member_id: uuid.UUID
    trainer_gym_user_id: uuid.UUID | None = Field(
        default=None, description="Managers only; trainers book for themselves"
    )
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _order(self) -> "PtSessionCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class PtSessionUpdate(StrictModel):
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    status: PtSessionStatus | None = None
    notes: str | None = Field(default=None, max_length=1000)


# --- trainers (staff) ----------------------------------------------------------------------


@trainers_router.get("", response_model=list[TrainerOut])
async def list_trainers(ctx: Reader, res: Res, include_disabled: bool = False) -> list[TrainerOut]:
    return [
        TrainerOut.of(r)
        for r in await TrainerService(res).list_trainers(ctx, include_disabled=include_disabled)
    ]


@trainers_router.get("/{gym_user_id}", response_model=TrainerDetailOut)
async def get_trainer(gym_user_id: uuid.UUID, ctx: Reader, res: Res) -> TrainerDetailOut:
    row, clients = await TrainerService(res).get_trainer(ctx, gym_user_id)
    if not ctx.has(TRAINERS_MANAGE) and gym_user_id != ctx.gym_user_id:
        clients = []  # trainers see only their own client list (resource policy)
    return TrainerDetailOut(
        **TrainerOut.of(row).model_dump(), clients=[ClientOut.of(c) for c in clients]
    )


@trainers_router.patch("/{gym_user_id}", response_model=TrainerOut)
async def update_trainer(
    gym_user_id: uuid.UUID, body: TrainerProfileUpdate, ctx: ManagerOrSelf, res: Res
) -> TrainerOut:
    changes = body.model_dump(exclude_unset=True)
    if "specializations" in changes and changes["specializations"] is not None:
        changes["specializations"] = sorted(
            {s.strip()[:40] for s in changes["specializations"] if s.strip()}
        )
    for key in ("specializations", "certifications"):
        if key in changes and changes[key] is None:
            changes[key] = []
    if "accepting_clients" in changes and changes["accepting_clients"] is None:
        changes.pop("accepting_clients")
    svc = TrainerService(res)
    await svc.update_profile(ctx, gym_user_id, changes)
    rows = [
        r
        for r in await svc.list_trainers(ctx, include_disabled=True)
        if r.gym_user.id == gym_user_id
    ]
    return TrainerOut.of(rows[0])


@trainers_router.post(
    "/{gym_user_id}/assignments", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED
)
async def assign_member(
    gym_user_id: uuid.UUID, body: AssignBody, ctx: Manager, res: Res
) -> AssignmentOut:
    a = await TrainerService(res).assign(ctx, gym_user_id, body.member_id, body.role)
    return AssignmentOut.model_validate(a, from_attributes=True)


@assignments_router.post("/{assignment_id}/end", response_model=AssignmentOut)
async def end_assignment(
    assignment_id: uuid.UUID, body: EndAssignmentBody, ctx: Manager, res: Res
) -> AssignmentOut:
    a = await TrainerService(res).end_assignment(ctx, assignment_id, body.reason)
    return AssignmentOut.model_validate(a, from_attributes=True)


# --- PT sessions (trainers: own; managers: anyone) -------------------------------------------


@sessions_router.get("", response_model=list[PtSessionOut])
async def list_sessions(
    ctx: ManagerOrSelf,
    res: Res,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    trainer_gym_user_id: uuid.UUID | None = None,
    member_id: uuid.UUID | None = None,
) -> list[PtSessionOut]:
    if to_date < from_date or to_date - from_date > timedelta(days=62):
        raise ValidationFailedError("Choose a range of up to two months", field="to")
    rows = await TrainerService(res).list_sessions(
        ctx, trainer_gu=trainer_gym_user_id, member_id=member_id, start=from_date, end=to_date
    )
    return [PtSessionOut.of(r) for r in rows]


async def _session(
    res: Resources, ctx: RequestContext, session_id: uuid.UUID, day: date
) -> PtSessionOut:
    rows = await TrainerService(res).list_sessions(
        ctx,
        trainer_gu=None,
        member_id=None,
        start=day - timedelta(days=1),
        end=day + timedelta(days=1),
    )
    return next(PtSessionOut.of(r) for r in rows if r.session.id == session_id)


@sessions_router.post("", response_model=PtSessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(body: PtSessionCreate, ctx: ManagerOrSelf, res: Res) -> PtSessionOut:
    session_id = await TrainerService(res).create_session(
        ctx,
        trainer_gu=body.trainer_gym_user_id,
        member_id=body.member_id,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        notes=body.notes,
    )
    return await _session(res, ctx, session_id, body.starts_at.date())


@sessions_router.patch("/{session_id}", response_model=PtSessionOut)
async def update_session(
    session_id: uuid.UUID, body: PtSessionUpdate, ctx: ManagerOrSelf, res: Res
) -> PtSessionOut:
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k == "notes"
    }
    starts = await TrainerService(res).update_session(ctx, session_id, changes)
    return await _session(res, ctx, session_id, starts.date())


# --- trainer workspace (own clients only) --------------------------------------------------


class TrainerDashboardOut(BaseModel):
    today: date
    primary_clients: int
    total_clients: int
    sessions: list[PtSessionOut]
    ending_soon: list[ClientOut]


@workspace_router.get("/dashboard", response_model=TrainerDashboardOut)
async def my_dashboard(ctx: Workspace, res: Res) -> TrainerDashboardOut:
    d = await TrainerService(res).my_dashboard(ctx)
    return TrainerDashboardOut(
        today=d["today"],
        primary_clients=d["primary_clients"],
        total_clients=len(d["clients"]),
        sessions=[PtSessionOut.of(r) for r in d["sessions"]],
        ending_soon=[ClientOut.of(c) for c in d["ending_soon"]],
    )


@workspace_router.get("/members", response_model=list[ClientOut])
async def my_members(ctx: AssignedReader, res: Res) -> list[ClientOut]:
    assert ctx.gym_user_id is not None
    return [ClientOut.of(c) for c in await TrainerService(res).clients(ctx, ctx.gym_user_id)]


class AssignedMemberOut(BaseModel):
    """What a trainer may see: coaching-relevant details only (no payments or balances)."""

    id: uuid.UUID
    member_code: str
    full_name: str
    phone: str | None
    email: str | None
    date_of_birth: date | None
    sex: str | None
    emergency_contact: EmergencyContact | None
    status: MemberStatusLiteral
    current_term: TermBrief | None
    my_role: Literal["primary", "secondary"]
    trainers: list[str]
    notes: list[NoteOut]
    upcoming_sessions: list[PtSessionOut]


@workspace_router.get("/members/{member_id}", response_model=AssignedMemberOut)
async def my_member(member_id: uuid.UUID, ctx: AssignedReader, res: Res) -> AssignedMemberOut:
    svc = TrainerService(res)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        member = await svc.assigned_member(s, ctx, member_id)
        trainers = await member_trainers(s, ctx.tenant_id, member.id)
        notes = await svc.trainer_notes(s, ctx.tenant_id, member.id)
        current = (await svc._current_terms(s, ctx.tenant_id, [member.id])).get(member.id)
        today, _ = await svc._today(s, ctx.tenant_id)
    sessions = await svc.list_sessions(
        ctx,
        trainer_gu=ctx.gym_user_id,
        member_id=member.id,
        start=today,
        end=today + timedelta(days=30),
    )
    mine = next(t for t in trainers if t.assignment.trainer_gym_user_id == ctx.gym_user_id)
    ec = member.emergency_contact
    return AssignedMemberOut(
        id=member.id,
        member_code=member.member_code,
        full_name=member.full_name,
        phone=member.phone,
        email=member.email,
        date_of_birth=member.date_of_birth,
        sex=member.sex,
        emergency_contact=EmergencyContact.model_validate(ec) if ec else None,
        status=member.status,
        current_term=term_brief(current),
        my_role=mine.assignment.role,
        trainers=[t.trainer_name for t in trainers],
        notes=[
            NoteOut(
                id=n.id, body=n.body, visibility="trainer", author_name=a, created_at=n.created_at
            )
            for n, a in notes
        ],
        upcoming_sessions=[PtSessionOut.of(r) for r in sessions],
    )


class TrainerNoteCreate(StrictModel):
    body: str = Field(min_length=1, max_length=2000)


@workspace_router.post(
    "/members/{member_id}/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED
)
async def add_trainer_note(
    member_id: uuid.UUID, body: TrainerNoteCreate, ctx: Workspace, res: Res
) -> NoteOut:
    svc = TrainerService(res)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        member = await svc.assigned_member(s, ctx, member_id)
        note = MemberNote(
            gym_id=ctx.tenant_id,
            member_id=member.id,
            author_id=ctx.user_id,
            body=body.body,
            visibility="trainer",
        )
        s.add(note)
        await s.flush()
        await s.refresh(note)
        return NoteOut(
            id=note.id,
            body=note.body,
            visibility="trainer",
            author_name=None,
            created_at=note.created_at,
        )
