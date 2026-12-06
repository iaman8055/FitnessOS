import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.identifiers import normalize_phone
from app.modules.leads.schemas import LeadStatus
from app.schemas import StrictModel


class AccountOut(BaseModel):
    provider: Literal["meta", "fake", "disabled"]
    connected: bool
    status: Literal["active", "error", "disconnected"] | None
    waba_id: str | None
    phone_number_id: str | None
    display_phone: str | None
    verified_name: str | None
    token_hint: str | None
    last_error: str | None
    templates_synced_at: datetime | None
    webhook_url: str
    webhook_ready: bool = Field(description="App secret and verify token are configured")
    can_simulate: bool = Field(description="Development only: inbound messages can be faked")


class AccountConnect(StrictModel):
    waba_id: str = Field(pattern=r"^[0-9]{5,32}$", description="WhatsApp Business Account ID")
    phone_number_id: str = Field(pattern=r"^[0-9]{5,32}$")
    access_token: str = Field(
        min_length=20, max_length=1024, description="System-user token, stored encrypted"
    )


class TemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    language: str
    category: str
    status: str
    body: str | None
    param_count: int
    synced_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: Literal["in", "out"]
    type: str
    body: str
    template_name: str | None
    status: Literal["received", "queued", "sent", "delivered", "read", "failed"]
    error: str | None
    sent_by_name: str | None
    created_at: datetime
    sent_at: datetime | None
    status_at: datetime | None


class ConversationOut(BaseModel):
    id: uuid.UUID
    contact_phone: str
    contact_name: str | None
    lead_id: uuid.UUID | None
    lead_name: str | None
    lead_status: LeadStatus | None
    member_id: uuid.UUID | None
    member_name: str | None
    last_message_at: datetime | None
    last_message_preview: str | None
    unread_count: int
    window_open: bool = Field(description="Free-form replies allowed (24 h after their message)")
    window_closes_at: datetime | None
    opted_out: bool


class SendRules(BaseModel):
    account_connected: bool
    can_text: bool
    can_template: bool
    blocked_reason: str | None


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]
    rules: SendRules


class LeadConversationOut(BaseModel):
    conversation: ConversationDetailOut | None
    rules: SendRules


class SendBody(StrictModel):
    text: str | None = Field(default=None, min_length=1, max_length=4096)
    template_name: str | None = Field(default=None, max_length=512)
    language: str | None = Field(default=None, max_length=15)
    params: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("params")
    @classmethod
    def _params(cls, v: list[str]) -> list[str]:
        if any(not p.strip() or len(p) > 1000 for p in v):
            raise ValueError("Fill in every template value (up to 1000 characters)")
        return [p.strip() for p in v]

    @model_validator(mode="after")
    def _one(self) -> "SendBody":
        if (self.text is None) == (self.template_name is None):
            raise ValueError("Send either text or a template")
        return self


class SimulateInbound(StrictModel):
    phone: str = Field(max_length=20)
    name: str | None = Field(default=None, max_length=120)
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str) -> str:
        n = normalize_phone(v)
        if n is None:
            raise ValueError("Enter a valid phone number")
        return n
