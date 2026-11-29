from typing import Literal

from pydantic import BaseModel


class LiveResponse(BaseModel):
    status: Literal["ok"]
    version: str


class CheckResult(BaseModel):
    status: Literal["ok", "fail", "stale", "unknown"]
    latency_ms: float | None = None
    age_seconds: float | None = None
    error: str | None = None


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    checks: dict[str, CheckResult]
