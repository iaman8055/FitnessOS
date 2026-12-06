"""Single source of "now" so expiry logic can be time-travelled in tests."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)
