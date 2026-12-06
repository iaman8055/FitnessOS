import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ColumnKindLiteral = Literal["text", "number", "money", "date", "datetime", "percent", "status"]
FilterKindLiteral = Literal[
    "date_range", "branch", "select", "membership_plan", "staff", "saas_plan"
]
ExportFormat = Literal["csv", "pdf"]
ExportStatus = Literal["queued", "running", "ready", "failed", "expired"]


class ReportColumnOut(BaseModel):
    key: str
    label: str
    kind: ColumnKindLiteral
    currency_key: str | None


class FilterOption(BaseModel):
    value: str
    label: str


class ReportFilterOut(BaseModel):
    key: str
    label: str
    kind: FilterKindLiteral
    options: list[FilterOption]
    default: str | None
    required: bool
    default_days: int | None


class ReportDefOut(BaseModel):
    key: str
    category: str
    title: str
    description: str
    columns: list[ReportColumnOut]
    filters: list[ReportFilterOut]
    advanced: bool
    available: bool
    unavailable_reason: str | None
    pdf: bool
    default_sort: str | None
    default_desc: bool


class ReportCatalogOut(BaseModel):
    reports: list[ReportDefOut]
    can_export: bool
    timezone: str


class ReportQuery(BaseModel):
    params: dict[str, str] = Field(default_factory=dict, max_length=20)
    sort: str | None = Field(default=None, max_length=48)
    desc: bool | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=200)


class SummaryOut(BaseModel):
    label: str
    value: Any
    kind: ColumnKindLiteral
    currency: str | None


class ReportDataOut(BaseModel):
    key: str
    title: str
    params: dict[str, str]
    columns: list[ReportColumnOut]
    rows: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    sort: str | None
    desc: bool
    summary: list[SummaryOut]
    currency: str | None
    truncated: bool
    notes: list[str]
    generated_at: datetime


class ExportCreate(ReportQuery):
    format: ExportFormat = "csv"


class ExportOut(BaseModel):
    id: uuid.UUID
    report_key: str
    report_title: str
    format: ExportFormat
    params: dict[str, str]
    status: ExportStatus
    row_count: int | None
    size_bytes: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    download_url: str | None
