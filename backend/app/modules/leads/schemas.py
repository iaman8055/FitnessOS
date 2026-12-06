import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.identifiers import normalize_phone
from app.schemas import StrictModel

LeadStatus = Literal[
    "new", "contacted", "visit_scheduled", "interested", "follow_up", "converted", "lost"
]
# Statuses staff can set by hand (conversion has its own endpoint).
EditableStatus = Literal["new", "contacted", "visit_scheduled", "interested", "follow_up", "lost"]
LeadSource = Literal[
    "walk_in", "phone_call", "whatsapp", "website", "referral", "social_media", "other"
]
Channel = Literal["call", "whatsapp", "visit", "sms", "email", "other"]
Method = Literal["cash", "upi", "card", "bank_transfer", "cheque", "other"]


def _phone(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    n = normalize_phone(v)
    if n is None:
        raise ValueError("Enter a valid phone number")
    return n


class LeadFields(StrictModel):
    phone: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    source: LeadSource | None = None
    interest: str | None = Field(default=None, max_length=200)
    preferred_duration: str | None = Field(default=None, max_length=40)
    interested_plan_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = Field(default=None, description="gym_user id of the owner")

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        return _phone(v)


class LeadCreate(LeadFields):
    name: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=1000)
    first_followup_at: datetime | None = None
    whatsapp_opt_in: bool = Field(
        default=False, description="The person agreed to receive WhatsApp messages from the gym"
    )
    allow_duplicate: bool = False

    @model_validator(mode="after")
    def _contact(self) -> "LeadCreate":
        if not self.phone and not self.email:
            raise ValueError("Add a phone number or an email")
        return self


class LeadUpdate(LeadFields):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: EditableStatus | None = None
    lost_reason: str | None = Field(default=None, max_length=200)
    visit_at: datetime | None = None
    whatsapp_opt_in: bool | None = None


class LeadOut(BaseModel):
    id: uuid.UUID
    name: str
    phone: str | None
    email: str | None
    source: LeadSource
    interest: str | None
    preferred_duration: str | None
    interested_plan_id: uuid.UUID | None
    interested_plan_name: str | None
    branch_id: uuid.UUID | None
    branch_name: str | None
    assigned_to: uuid.UUID | None
    assigned_name: str | None
    status: LeadStatus
    lost_reason: str | None
    next_followup_at: datetime | None
    overdue: bool
    last_contacted_at: datetime | None
    visit_at: datetime | None
    converted_member_id: uuid.UUID | None
    converted_at: datetime | None
    whatsapp_opt_in_at: datetime | None
    whatsapp_opt_out_at: datetime | None
    conversation_id: uuid.UUID | None
    unread_messages: int
    created_at: datetime
    updated_at: datetime


class FollowupCreate(StrictModel):
    due_at: datetime
    channel: Channel = "call"
    note: str | None = Field(default=None, max_length=500)
    assigned_to: uuid.UUID | None = None


class FollowupComplete(StrictModel):
    outcome: str = Field(min_length=1, max_length=500)
    status: EditableStatus | None = Field(default=None, description="Move the lead to this status")
    lost_reason: str | None = Field(default=None, max_length=200)
    next_followup: FollowupCreate | None = None


class FollowupOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    lead_name: str
    lead_phone: str | None
    lead_status: LeadStatus
    due_at: datetime
    channel: Channel
    note: str | None
    assigned_to: uuid.UUID | None
    assigned_name: str | None
    done_at: datetime | None
    outcome: str | None
    cancelled_at: datetime | None
    overdue: bool


class ActivityOut(BaseModel):
    id: uuid.UUID
    kind: str
    body: str | None
    data: dict[str, Any] | None
    actor_name: str | None
    created_at: datetime


class LeadDetailOut(LeadOut):
    followups: list[FollowupOut]
    activities: list[ActivityOut]
    member_name: str | None
    member_code: str | None


class LeadNoteCreate(StrictModel):
    body: str = Field(min_length=1, max_length=1000)


class PipelineColumn(BaseModel):
    status: LeadStatus
    count: int
    leads: list[LeadOut]


class PipelineStats(BaseModel):
    open: int
    new_this_month: int
    converted_this_month: int
    lost_this_month: int
    followups_due_today: int
    followups_overdue: int
    conversion_rate_90d: float | None = Field(
        description="Converted / (converted + lost) for leads closed in the last 90 days"
    )
    by_source_90d: dict[str, int]


class PipelineOut(BaseModel):
    columns: list[PipelineColumn]
    stats: PipelineStats


# --- conversion -----------------------------------------------------------------------------


class ConvertMember(StrictModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    date_of_birth: date | None = None
    sex: Literal["female", "male", "other"] | None = None
    home_branch_id: uuid.UUID | None = None

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        return _phone(v)


class ConvertMembership(StrictModel):
    plan_id: uuid.UUID
    start_date: date | None = None
    discount_minor: int = Field(default=0, ge=0)
    discount_reason: str | None = Field(default=None, max_length=200)


class ConvertPayment(StrictModel):
    amount_minor: int = Field(gt=0)
    method: Method
    reference: str | None = Field(default=None, max_length=100)


class ConvertTrainer(StrictModel):
    trainer_gym_user_id: uuid.UUID
    role: Literal["primary", "secondary"] = "primary"


class ConvertBody(StrictModel):
    member: ConvertMember | None = Field(
        default=None, description="Create a new member from these details"
    )
    existing_member_id: uuid.UUID | None = Field(
        default=None, description="Or link the enquiry to a member who already exists"
    )
    allow_duplicate_phone: bool = False
    membership: ConvertMembership | None = None
    payment: ConvertPayment | None = None
    trainer: ConvertTrainer | None = None

    @model_validator(mode="after")
    def _shape(self) -> "ConvertBody":
        if (self.member is None) == (self.existing_member_id is None):
            raise ValueError("Send either member details or existing_member_id")
        if self.payment is not None and self.membership is None:
            raise ValueError("A payment needs a membership to pay for")
        return self


class ConvertOut(BaseModel):
    lead_id: uuid.UUID
    member_id: uuid.UUID
    member_code: str
    created_member: bool
    subscription_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    receipt_no: str | None
    assignment_id: uuid.UUID | None


class AssigneeOut(BaseModel):
    gym_user_id: uuid.UUID
    name: str
    kind: Literal["owner", "staff", "trainer"]
