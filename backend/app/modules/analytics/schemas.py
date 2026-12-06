import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

CrowdLevel = Literal["quiet", "moderate", "busy"]
EstimateMethod = Literal["measured", "mixed", "assumed"]


class HeatCell(BaseModel):
    weekday: int  # 0 = Monday
    hour: int
    avg_check_ins: float
    avg_present: float
    open: bool


class HourPoint(BaseModel):
    hour: int
    avg_check_ins: float
    avg_present: float


class WeekdayPoint(BaseModel):
    weekday: int
    days: int
    avg_check_ins: float


class DayPoint(BaseModel):
    date: date
    check_ins: int
    unique_members: int


class TodayHour(BaseModel):
    hour: int
    check_ins: int
    present: int
    usual_present: float


class Slot(BaseModel):
    weekday: int
    hour: int
    avg_present: float
    avg_check_ins: float


class EstimateInfo(BaseModel):
    method: EstimateMethod
    assumed_visit_minutes: int
    measured_share: float
    avg_measured_minutes: int | None


class PeakHoursOut(BaseModel):
    timezone: str
    branch_id: uuid.UUID | None
    start: date
    end: date
    days: int
    days_observed: int
    days_with_visits: int
    sufficient: bool
    computed_at: datetime | None
    check_ins: int
    unique_members: int
    avg_daily_check_ins: float
    opening_hours_known: bool
    estimate: EstimateInfo
    heatmap: list[HeatCell]
    by_hour: list[HourPoint]
    by_weekday: list[WeekdayPoint]
    daily: list[DayPoint]
    busiest: list[Slot]
    quietest: list[Slot]
    today: list[TodayHour]
    today_date: date
    notes: list[str]


class CrowdHour(BaseModel):
    hour: int
    level: CrowdLevel
    relative: float  # 0..1 against this branch's busiest usual hour
    open: bool


class CrowdInsightsOut(BaseModel):
    available: bool
    reason: str | None
    branch_name: str | None
    weekday: int
    now_hour: int
    now_level: CrowdLevel | None
    now_label: str | None
    live_level: CrowdLevel | None
    live_label: str | None
    hours: list[CrowdHour]
    quiet_times_today: list[int]
    basis: str
