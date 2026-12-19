import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import StrictModel


class LoginRequest(StrictModel):
    identifier: str = Field(min_length=3, max_length=254, description="Email or phone number")
    password: str = Field(min_length=1, max_length=128)
    gym_id: uuid.UUID | None = Field(
        default=None, description="Sign straight into this gym (must be one of your gyms)"
    )


class SwitchTenantRequest(StrictModel):
    gym_id: uuid.UUID | None = Field(
        description="Gym to switch to, or null for the platform console (platform admins)"
    )


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    expires_at: datetime
    scope: Literal["platform", "tenant", "user"]
    gym_id: uuid.UUID | None


class UserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    is_platform_admin: bool
    email_verified: bool


class MembershipOut(BaseModel):
    gym_id: uuid.UUID
    gym_name: str
    gym_slug: str
    gym_status: str
    kind: Literal["owner", "staff", "trainer", "member"]
    status: Literal["invited", "active", "disabled"]


class CurrentGymOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    timezone: str
    kind: Literal["owner", "staff", "trainer", "member", "support"]
    gym_user_id: uuid.UUID | None
    brand_color: str | None = None
    logo_url: str | None = None


class SupportSessionOut(BaseModel):
    id: uuid.UUID
    mode: Literal["read", "write"]
    reason: str
    expires_at: datetime


class MeResponse(BaseModel):
    user: UserOut
    scope: Literal["platform", "tenant", "user"]
    session_id: uuid.UUID
    gym: CurrentGymOut | None
    support: SupportSessionOut | None
    permissions: list[str]
    memberships: list[MembershipOut]


class SessionOut(BaseModel):
    id: uuid.UUID
    scope: str
    gym_id: uuid.UUID | None
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool


class ForgotPasswordRequest(StrictModel):
    identifier: str = Field(min_length=3, max_length=254)


class ResetPasswordRequest(StrictModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(StrictModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class MessageResponse(BaseModel):
    detail: str
