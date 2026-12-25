"""Typed gym settings stored in ``gyms.settings`` (jsonb). Unknown keys are rejected on write;
missing keys take the defaults below, so adding a setting needs no data migration."""

from functools import lru_cache
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


@lru_cache(maxsize=1)
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


def _check_tz(value: str) -> str:
    if value not in _timezones():
        raise ValueError("Unknown time zone. Use an IANA name such as Asia/Kolkata.")
    return value


TimeZone = Annotated[str, AfterValidator(_check_tz)]


class GymSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_starts_on: Literal["mon", "sun"] = "mon"
    date_format: Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"] = "DD/MM/YYYY"
    # ADR-012: optionally show WHO Asian BMI cut-offs alongside the standard ones.
    bmi_asian_cutoffs: bool = True
    # Biometric raw-event retention and duplicate-punch window (used from Phase 11).
    raw_event_retention_days: int = Field(default=180, ge=30, le=730)
    attendance_duplicate_window_minutes: int = Field(default=10, ge=1, le=240)
    # Peak-hour crowd estimates (Phase 12): a visit with no check-out is assumed to last this.
    attendance_assumed_visit_minutes: int = Field(default=60, ge=15, le=240)
    # Workout and meal plans generated for a member when they first open the app:
    # auto_publish = the member gets them straight away; trainer_review = they wait as drafts
    # for a trainer to review and publish; off = no automatic plans.
    member_ai_plans: Literal["auto_publish", "trainer_review", "off"] = "auto_publish"


class GymSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_starts_on: Literal["mon", "sun"] | None = None
    date_format: Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"] | None = None
    bmi_asian_cutoffs: bool | None = None
    raw_event_retention_days: int | None = Field(default=None, ge=30, le=730)
    attendance_duplicate_window_minutes: int | None = Field(default=None, ge=1, le=240)
    attendance_assumed_visit_minutes: int | None = Field(default=None, ge=15, le=240)
    member_ai_plans: Literal["auto_publish", "trainer_review", "off"] | None = None


def load_settings(raw: dict[str, Any] | None) -> GymSettings:
    """Tolerant read: ignores keys a newer/older version doesn't know."""
    known = {k: v for k, v in (raw or {}).items() if k in GymSettings.model_fields}
    return GymSettings.model_validate(known)


def apply_patch(raw: dict[str, Any] | None, patch: GymSettingsPatch) -> dict[str, Any]:
    merged = load_settings(raw).model_dump() | patch.model_dump(exclude_none=True)
    return GymSettings.model_validate(merged).model_dump()
