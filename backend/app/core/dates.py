"""Gym-local calendar helpers. Membership dates are calendar dates in the gym's time zone."""

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.clock import utcnow


def local_today(timezone: str, now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(ZoneInfo(timezone)).date()


def add_months(value: date, months: int) -> date:
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    return value.replace(
        year=year, month=month, day=min(value.day, calendar.monthrange(year, month)[1])
    )


def term_end(start: date, value: int, unit: str) -> date:
    """Last day of a term: 1 month from 15 Jan → 14 Feb; 30 days from 1 Jan → 30 Jan."""
    if unit == "day":
        return start + timedelta(days=value - 1)
    return add_months(start, value) - timedelta(days=1)


def local_day_bounds(day: date, timezone: str) -> tuple[datetime, datetime]:
    """[start, end) instants of a gym-local calendar day."""
    tz = ZoneInfo(timezone)
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    return start, start + timedelta(days=1)
