import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas import StrictModel

Direction = Literal["in", "out", "unknown"]
DirectionMode = Literal["entry_only", "in_out"]

# --- devices & agents ----------------------------------------------------------------------


class DeviceCreate(StrictModel):
    branch_id: uuid.UUID
    name: str = Field(min_length=2, max_length=80)
    connection_method: Literal["adms_push", "agent"]
    agent_id: uuid.UUID | None = None
    manufacturer: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    firmware: str | None = Field(default=None, max_length=60)
    serial_no: str | None = Field(
        default=None, min_length=4, max_length=40, pattern=r"^[A-Za-z0-9_-]+$"
    )
    direction_mode: DirectionMode = "entry_only"
    timezone: str | None = Field(default=None, max_length=64)
    ip_allowlist: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("serial_no")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class DeviceUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    branch_id: uuid.UUID | None = None
    manufacturer: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    firmware: str | None = Field(default=None, max_length=60)
    direction_mode: DirectionMode | None = None
    timezone: str | None = Field(default=None, max_length=64)
    ip_allowlist: list[str] | None = Field(default=None, max_length=10)
    status: Literal["active", "disabled"] | None = None


class DeviceOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    branch_name: str
    name: str
    connection_method: Literal["adms_push", "agent"]
    agent_id: uuid.UUID | None
    agent_name: str | None
    manufacturer: str | None
    model: str | None
    firmware: str | None
    serial_no: str | None
    direction_mode: DirectionMode
    timezone: str | None
    ip_allowlist: list[str]
    status: Literal["active", "disabled"]
    health: Literal["online", "stale", "never_seen", "disabled"]
    last_seen_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    enrollments: int
    unmapped_refs: int


class AgentCreate(StrictModel):
    branch_id: uuid.UUID
    name: str = Field(min_length=2, max_length=80)


class AgentUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    status: Literal["active", "disabled"] | None = None


class AgentOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    branch_name: str
    name: str
    status: Literal["active", "disabled"]
    health: Literal["online", "stale", "never_seen", "disabled"]
    version: str | None
    hostname: str | None
    last_heartbeat_at: datetime | None
    last_error: str | None
    credential_hint: str | None
    devices: int


class AgentCredentialOut(BaseModel):
    agent: AgentOut
    token: str = Field(description="Shown once. Put it in the agent's config file.")


class SyncLogOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID | None
    agent_id: uuid.UUID | None
    started_at: datetime
    finished_at: datetime | None
    events_received: int
    events_new: int
    status: Literal["ok", "partial", "error"]
    error: str | None


# --- enrolments & unmapped -----------------------------------------------------------------


class EnrollmentCreate(StrictModel):
    member_id: uuid.UUID
    device_user_ref: str = Field(min_length=1, max_length=40)
    device_id: uuid.UUID | None = Field(
        default=None, description="Omit when the same user number is used on every device"
    )
    consent_confirmed: bool = Field(
        description="The member agreed to biometric enrolment on the device"
    )


class EnrollmentOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    member_code: str
    device_id: uuid.UUID | None
    device_name: str | None
    device_user_ref: str
    consent_recorded_at: datetime
    created_at: datetime


class UnmappedOut(BaseModel):
    device_id: uuid.UUID
    device_name: str
    branch_name: str
    device_user_ref: str
    events: int
    first_seen: datetime
    last_seen: datetime


class ResolveUnmappedBody(StrictModel):
    device_id: uuid.UUID
    device_user_ref: str = Field(min_length=1, max_length=40)
    action: Literal["map", "ignore"]
    member_id: uuid.UUID | None = None
    scope: Literal["device", "gym"] = Field(
        default="device", description="Map this user number on this device only, or gym-wide"
    )
    consent_confirmed: bool = False


class ResolveResult(BaseModel):
    events: int
    attendance_created: int


# --- attendance ----------------------------------------------------------------------------


class CheckInBody(StrictModel):
    member_id: uuid.UUID
    branch_id: uuid.UUID | None = Field(
        default=None, description="Defaults to the member's home branch"
    )
    at: datetime | None = Field(default=None, description="Defaults to now; up to 7 days back")
    note: str | None = Field(default=None, max_length=200)


class AttendanceVoidBody(StrictModel):
    reason: str = Field(min_length=3, max_length=200)


class AttendanceOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str
    member_code: str
    branch_id: uuid.UUID
    branch_name: str
    check_in_at: datetime
    check_out_at: datetime | None
    local_date: date
    source: Literal["device", "manual"]
    device_name: str | None
    punches: int
    membership_status: str | None
    note: str | None
    voided_at: datetime | None
    void_reason: str | None


class AttendancePage(BaseModel):
    items: list[AttendanceOut]
    total: int
    page: int
    page_size: int


class AttendanceToday(BaseModel):
    date: date
    check_ins: int
    unique_members: int
    last_hour: int
    by_branch: list[dict[str, Any]]
    unmapped_refs: int
    devices_offline: int
    occupancy_note: str


class CheckInResult(BaseModel):
    record: AttendanceOut
    warning: str | None = Field(description="Shown to the front desk, e.g. membership expired")


class MyAttendanceOut(BaseModel):
    visits_this_month: int
    visits_last_30_days: int
    last_visit_at: datetime | None
    recent: list[dict[str, Any]]


# --- ingestion (agents) --------------------------------------------------------------------


class AgentPunch(StrictModel):
    device_id: uuid.UUID
    device_user_ref: str = Field(min_length=1, max_length=40)
    punched_at: datetime = Field(description="With offset, or device-local wall clock without one")
    direction: Direction = "unknown"
    verify_mode: str | None = Field(default=None, max_length=16)
    raw: dict[str, Any] | None = None


class AgentEventsBody(StrictModel):
    agent_version: str = Field(max_length=20)
    events: list[AgentPunch] = Field(max_length=500)


class AgentEventsResult(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[str]


class AgentDeviceStatus(StrictModel):
    device_id: uuid.UUID
    reachable: bool
    error: str | None = Field(default=None, max_length=300)


class AgentHeartbeatBody(StrictModel):
    version: str = Field(max_length=20)
    hostname: str | None = Field(default=None, max_length=80)
    devices: list[AgentDeviceStatus] = Field(default_factory=list, max_length=50)
    error: str | None = Field(default=None, max_length=300)


class AgentDeviceConfig(BaseModel):
    device_id: uuid.UUID
    name: str
    manufacturer: str | None
    model: str | None
    direction_mode: DirectionMode
    timezone: str


class AgentHeartbeatResult(BaseModel):
    server_time: datetime
    latest_agent_version: str
    devices: list[AgentDeviceConfig]
