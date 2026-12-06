"""Device-neutral punch representation (ARCHITECTURE §10).

Every adapter (ADMS push, local agent sources) turns vendor data into ``Punch`` values; the
ingestion service stores them as raw events and the worker does the rest. No adapter ever
sees or forwards biometric templates.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Direction = Literal["in", "out", "unknown"]


@dataclass(frozen=True, slots=True)
class Punch:
    device_user_ref: str
    # Naive = device-local wall clock (converted with the device/gym time zone on ingest).
    punched_at: datetime
    direction: Direction = "unknown"
    verify_mode: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)
