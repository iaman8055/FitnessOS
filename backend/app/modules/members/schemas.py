import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.identifiers import normalize_phone
from app.modules.members.service import MemberDetail, MemberListRow, TermView
from app.modules.memberships.models import MembershipFreeze, MembershipPlan, MemberSubscription
from app.modules.payments.models import Payment, PaymentAllocation
from app.schemas import StrictModel

MemberStatusLiteral = Literal["none", "scheduled", "active", "frozen", "grace", "expired"]
TermStatus = Literal["scheduled", "active", "frozen", "grace", "expired", "cancelled"]
Method = Literal["cash", "upi", "card", "bank_transfer", "cheque", "other"]


def _phone(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    n = normalize_phone(v)
    if n is None:
        raise ValueError("Enter a valid phone number")
    return n


class EmergencyContact(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(max_length=20)
    relation: str | None = Field(default=None, max_length=40)

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str) -> str:
        n = _phone(v)
        if n is None:
            raise ValueError("Enter a valid phone number")
        return n


class MemberFields(StrictModel):
    last_name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    date_of_birth: date | None = None
    sex: Literal["female", "male", "other"] | None = None
    home_branch_id: uuid.UUID | None = None
    emergency_contact: EmergencyContact | None = None

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        return _phone(v)

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is not None and (v > date.today() or v.year < 1900):
            raise ValueError("Enter a valid date of birth")
        return v


class MemberCreate(MemberFields):
    first_name: str = Field(min_length=1, max_length=80)
    member_code: str | None = Field(
        default=None, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9-]+$"
    )
    joined_on: date | None = None
    allow_duplicate_phone: bool = False


class MemberUpdate(MemberFields):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    member_code: str | None = Field(
        default=None, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9-]+$"
    )
    allow_duplicate_phone: bool = False


class TermBrief(BaseModel):
    id: uuid.UUID
    plan_name: str
    status: TermStatus
    start_date: date
    end_date: date


def term_brief(sub: MemberSubscription | None) -> TermBrief | None:
    if sub is None:
        return None
    return TermBrief(
        id=sub.id,
        plan_name=sub.plan_name,
        status=sub.status,
        start_date=sub.start_date,
        end_date=sub.end_date,
    )


class MemberListItem(BaseModel):
    id: uuid.UUID
    member_code: str
    full_name: str
    phone: str | None
    email: str | None
    status: MemberStatusLiteral
    home_branch_id: uuid.UUID | None
    branch_name: str | None
    current_term: TermBrief | None
    balance_minor: int
    has_app: bool
    joined_on: date

    @classmethod
    def of(cls, r: MemberListRow) -> "MemberListItem":
        m = r.member
        return cls(
            id=m.id,
            member_code=m.member_code,
            full_name=m.full_name,
            phone=m.phone,
            email=m.email,
            status=m.status,
            home_branch_id=m.home_branch_id,
            branch_name=r.branch_name,
            current_term=term_brief(r.current),
            balance_minor=r.balance_minor,
            has_app=r.has_app,
            joined_on=m.joined_on,
        )


class FreezeOut(BaseModel):
    id: uuid.UUID
    start_date: date
    end_date: date
    reason: str | None
    ended_early_on: date | None

    @classmethod
    def of(cls, f: MembershipFreeze) -> "FreezeOut":
        return cls.model_validate(f, from_attributes=True)


class TermOut(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    status: TermStatus
    start_date: date
    end_date: date
    duration_value: int
    duration_unit: str
    currency: str
    price_minor: int
    registration_fee_minor: int
    discount_minor: int
    discount_reason: str | None
    amount_due_minor: int
    paid_minor: int
    balance_minor: int
    grace_days: int
    freeze_max_days: int
    freeze_max_times: int
    freeze_days_used: int
    freezes_used: int
    freezes: list[FreezeOut]
    renewed_from_id: uuid.UUID | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    days_left: int | None

    @classmethod
    def of(cls, t: TermView, today: date) -> "TermOut":
        x = t.sub
        live = x.status in ("active", "frozen", "scheduled")
        return cls(
            id=x.id,
            plan_id=x.plan_id,
            plan_name=x.plan_name,
            status=x.status,
            start_date=x.start_date,
            end_date=x.end_date,
            duration_value=x.duration_value,
            duration_unit=x.duration_unit,
            currency=x.currency,
            price_minor=x.price_minor,
            registration_fee_minor=x.registration_fee_minor,
            discount_minor=x.discount_minor,
            discount_reason=x.discount_reason,
            amount_due_minor=x.amount_due_minor,
            paid_minor=t.paid_minor,
            balance_minor=t.balance_minor,
            grace_days=x.grace_days,
            freeze_max_days=x.freeze_max_days,
            freeze_max_times=x.freeze_max_times,
            freeze_days_used=x.freeze_days_used,
            freezes_used=x.freezes_used,
            freezes=[FreezeOut.of(f) for f in t.freezes],
            renewed_from_id=x.renewed_from_id,
            cancelled_at=x.cancelled_at,
            cancel_reason=x.cancel_reason,
            days_left=(x.end_date - today).days + 1 if live and x.end_date >= today else None,
        )


class AllocationOut(BaseModel):
    subscription_id: uuid.UUID
    amount_minor: int


class PaymentOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str | None = None
    member_code: str | None = None
    receipt_no: str
    amount_minor: int
    currency: str
    method: Method
    paid_at: datetime
    reference: str | None
    notes: str | None
    status: Literal["recorded", "void"]
    void_reason: str | None
    allocations: list[AllocationOut]

    @classmethod
    def of(
        cls,
        p: Payment,
        allocs: list[PaymentAllocation],
        member_name: str | None = None,
        member_code: str | None = None,
    ) -> "PaymentOut":
        return cls(
            id=p.id,
            member_id=p.member_id,
            member_name=member_name,
            member_code=member_code,
            receipt_no=p.receipt_no,
            amount_minor=p.amount_minor,
            currency=p.currency,
            method=p.method,
            paid_at=p.paid_at,
            reference=p.reference,
            notes=p.notes,
            status=p.status,
            void_reason=p.void_reason,
            allocations=[
                AllocationOut(subscription_id=a.subscription_id, amount_minor=a.amount_minor)
                for a in allocs
            ],
        )


class NoteOut(BaseModel):
    id: uuid.UUID
    body: str
    visibility: Literal["staff", "trainer"] = "staff"
    author_name: str | None
    created_at: datetime


class MemberTrainerOut(BaseModel):
    assignment_id: uuid.UUID
    trainer_gym_user_id: uuid.UUID
    trainer_name: str
    role: Literal["primary", "secondary"]
    starts_on: date


class MemberDetailOut(BaseModel):
    id: uuid.UUID
    member_code: str
    first_name: str
    last_name: str | None
    full_name: str
    phone: str | None
    email: str | None
    date_of_birth: date | None
    sex: str | None
    emergency_contact: dict[str, str | None] | None
    home_branch_id: uuid.UUID | None
    branch_name: str | None
    joined_on: date
    status: MemberStatusLiteral
    app_status: Literal["none", "invited", "active", "disabled", "invited_expired"]
    balance_minor: int
    terms: list[TermOut]
    payments: list[PaymentOut]
    notes: list[NoteOut]
    trainers: list[MemberTrainerOut]

    @classmethod
    def of(cls, d: MemberDetail) -> "MemberDetailOut":
        m = d.member
        return cls(
            id=m.id,
            member_code=m.member_code,
            first_name=m.first_name,
            last_name=m.last_name,
            full_name=m.full_name,
            phone=m.phone,
            email=m.email,
            date_of_birth=m.date_of_birth,
            sex=m.sex,
            emergency_contact=m.emergency_contact,
            home_branch_id=m.home_branch_id,
            branch_name=d.branch_name,
            joined_on=m.joined_on,
            status=m.status,
            app_status=d.app_status,
            balance_minor=sum(t.balance_minor for t in d.terms),
            terms=[TermOut.of(t, d.today) for t in d.terms],
            payments=[PaymentOut.of(p, a) for p, a in d.payments],
            notes=[
                NoteOut(
                    id=n.id,
                    body=n.body,
                    visibility=n.visibility,
                    author_name=a,
                    created_at=n.created_at,
                )
                for n, a in d.notes
            ],
            trainers=[
                MemberTrainerOut(
                    assignment_id=t.assignment.id,
                    trainer_gym_user_id=t.assignment.trainer_gym_user_id,
                    trainer_name=t.trainer_name,
                    role=t.assignment.role,
                    starts_on=t.assignment.starts_on,
                )
                for t in d.trainers
            ],
        )


class MembershipPlanOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    duration_value: int
    duration_unit: Literal["day", "month"]
    price_minor: int
    registration_fee_minor: int
    currency: str
    freeze_max_days: int
    freeze_max_times: int
    grace_days: int
    includes_pt: bool
    pt_sessions: int | None
    branch_ids: list[uuid.UUID] | None
    status: Literal["active", "archived"]
    sort_order: int

    @classmethod
    def of(cls, p: MembershipPlan) -> "MembershipPlanOut":
        return cls.model_validate(p, from_attributes=True)
