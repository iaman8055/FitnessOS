import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ChannelLiteral = Literal["in_app", "email", "whatsapp", "push"]
ExternalChannel = Literal["email", "whatsapp", "push"]
DeliveryStatus = Literal["queued", "sending", "sent", "delivered", "read", "failed", "skipped"]


# --- preferences (/me) ---------------------------------------------------------------------


class ChannelAvailability(BaseModel):
    channel: ExternalChannel
    available: bool
    reason: str | None = None


class TypePreferenceOut(BaseModel):
    type: str
    label: str
    description: str
    # in_app is always on (the bell is the record); external channels are the user's choice.
    email: bool
    whatsapp: bool
    push: bool


class PreferencesOut(BaseModel):
    channels: list[ChannelAvailability]
    types: list[TypePreferenceOut]
    push_public_key: str | None
    push_devices: int


class PreferenceItem(BaseModel):
    type: str = Field(max_length=48)
    channel: ExternalChannel
    enabled: bool


class PreferencesUpdate(BaseModel):
    items: list[PreferenceItem] = Field(min_length=1, max_length=100)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscribeBody(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000, pattern=r"^https://")
    keys: PushKeys
    user_agent: str | None = Field(default=None, max_length=200)


class PushUnsubscribeBody(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000)


# --- message templates (/gym) ----------------------------------------------------------------


class MessageTemplateOut(BaseModel):
    channel: ChannelLiteral
    enabled: bool
    subject: str | None
    body: str | None
    wa_template_name: str | None
    wa_language: str | None
    wa_params: list[str]
    updated_at: datetime
    updated_by_name: str | None


class NotificationTypeOut(BaseModel):
    type: str
    audience: Literal["member", "staff"]
    label: str
    description: str
    variables: list[str]
    default_title: str
    default_body: str
    email_default: bool
    push_default: bool
    overrides: list[MessageTemplateOut]


class WaTemplateOption(BaseModel):
    name: str
    language: str
    param_count: int
    body: str | None


class MessageTemplatesOut(BaseModel):
    types: list[NotificationTypeOut]
    whatsapp_connected: bool
    whatsapp_templates: list[WaTemplateOption]
    email_configured: bool
    push_configured: bool


class MessageTemplateUpdate(BaseModel):
    enabled: bool = True
    subject: str | None = Field(default=None, max_length=160)
    body: str | None = Field(default=None, max_length=4000)
    wa_template_name: str | None = Field(default=None, max_length=512)
    wa_language: str | None = Field(default=None, max_length=15)
    wa_params: list[str] = Field(default_factory=list, max_length=10)


# --- delivery log (/gym) ---------------------------------------------------------------------


class DeliveryOut(BaseModel):
    id: uuid.UUID
    notification_id: uuid.UUID
    type: str
    type_label: str
    title: str
    recipient_name: str | None
    recipient: str | None
    channel: ExternalChannel
    status: DeliveryStatus
    attempts: int
    next_attempt_at: datetime | None
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DeliveryStatsOut(BaseModel):
    window_hours: int
    queued: int
    sent: int
    failed: int
    skipped: int
