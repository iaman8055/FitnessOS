"""Report catalog (Phase 16, ADR-040).

A report is a code definition: columns, filters and a ``run`` coroutine that returns every row
(up to ``MAX_ROWS``) plus summary figures. The same result feeds the on-screen table (paged and
sorted in memory), CSV and PDF exports, so all three always agree. Totals are computed from the
source tables in the run, never from cached aggregates.
"""

import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from app.core.errors import ValidationFailedError

MAX_ROWS = 10_000
PDF_MAX_ROWS = 2_000

ColumnKind = Literal["text", "number", "money", "date", "datetime", "percent", "status"]
FilterKind = Literal["date_range", "branch", "select", "membership_plan", "staff", "saas_plan"]
Scope = Literal["gym", "platform"]


@dataclass(frozen=True, slots=True)
class Column:
    key: str
    label: str
    kind: ColumnKind = "text"
    # money: the row key holding the ISO currency (defaults to the report currency)
    currency_key: str | None = None
    align_right: bool = False


@dataclass(frozen=True, slots=True)
class Filter:
    key: str
    label: str
    kind: FilterKind
    options: tuple[tuple[str, str], ...] = ()  # select: (value, label)
    default: str | None = None
    required: bool = False
    # date_range: default window in days ending today (None = no default, optional filter)
    default_days: int | None = 30


@dataclass(frozen=True, slots=True)
class SummaryItem:
    label: str
    value: Any
    kind: ColumnKind = "number"
    currency: str | None = None


@dataclass
class ReportResult:
    rows: list[dict[str, Any]]
    summary: list[SummaryItem] = field(default_factory=list)
    currency: str | None = None
    truncated: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RunScope:
    """Who the report runs for: survives being queued for an export (no request needed)."""

    gym_id: uuid.UUID | None  # None for platform reports
    user_id: uuid.UUID
    branch_scope: tuple[uuid.UUID, ...] | None
    today: date


Params = Mapping[str, str]
Runner = Callable[[Any, RunScope, "ParsedParams"], Awaitable[ReportResult]]


@dataclass(frozen=True, slots=True)
class ReportDef:
    key: str
    scope: Scope
    category: str
    title: str
    description: str
    columns: tuple[Column, ...]
    filters: tuple[Filter, ...]
    run: Runner
    advanced: bool = False  # needs the ``advanced_reports`` plan feature
    feature: str | None = None  # another plan feature the data depends on
    pdf: bool = True
    default_sort: str | None = None
    default_desc: bool = False


@dataclass(frozen=True, slots=True)
class ParsedParams:
    values: dict[str, str]
    start: date | None = None
    end: date | None = None

    def get(self, key: str) -> str | None:
        return self.values.get(key) or None

    def uuid(self, key: str) -> uuid.UUID | None:
        raw = self.get(key)
        if raw is None:
            return None
        try:
            return uuid.UUID(raw)
        except ValueError as exc:
            raise ValidationFailedError("Invalid filter value", field=key) from exc

    def int(self, key: str, default: int) -> int:
        raw = self.get(key)
        return int(raw) if raw and raw.isdigit() else default


MAX_RANGE_DAYS = 731


def parse_params(report: ReportDef, raw: Params, today: date) -> ParsedParams:
    """Validate raw string filters against the report's declared filters."""
    values: dict[str, str] = {}
    start = end = None
    for f in report.filters:
        if f.kind == "date_range":
            s, e = raw.get("from") or "", raw.get("to") or ""
            if not s and not e and f.default_days is not None:
                end = today
                start = today - timedelta(days=f.default_days - 1)
            elif s or e:
                try:
                    start = date.fromisoformat(s) if s else None
                    end = date.fromisoformat(e) if e else today
                except ValueError as exc:
                    raise ValidationFailedError("Dates must be YYYY-MM-DD", field="from") from exc
                if start is None:
                    start = end - timedelta(days=(f.default_days or 30) - 1)
                if end < start:
                    raise ValidationFailedError(
                        "The start date is after the end date", field="from"
                    )
                if (end - start).days >= MAX_RANGE_DAYS:
                    raise ValidationFailedError("Choose a range of two years or less", field="from")
            if start is not None and end is not None:
                values["from"], values["to"] = start.isoformat(), end.isoformat()
            continue
        value = (raw.get(f.key) or f.default or "").strip()
        if not value:
            if f.required:
                raise ValidationFailedError(f"{f.label} is required", field=f.key)
            continue
        if f.kind == "select" and value not in {v for v, _ in f.options}:
            raise ValidationFailedError(f"Invalid {f.label.lower()}", field=f.key)
        if f.kind in ("branch", "membership_plan", "staff", "saas_plan"):
            try:
                uuid.UUID(value)
            except ValueError as exc:
                raise ValidationFailedError(f"Invalid {f.label.lower()}", field=f.key) from exc
        values[f.key] = value[:100]
    return ParsedParams(values, start, end)


def sort_rows(
    report: ReportDef, rows: list[dict[str, Any]], key: str | None, desc: bool
) -> list[dict[str, Any]]:
    key = key if key in {c.key for c in report.columns} else report.default_sort
    if key is None:
        return rows
    present = [r for r in rows if r.get(key) is not None]
    missing = [r for r in rows if r.get(key) is None]
    try:
        present.sort(key=lambda r: r[key], reverse=desc)
    except TypeError:
        present.sort(key=lambda r: str(r[key]), reverse=desc)
    return present + missing


_REGISTRY: dict[tuple[str, str], ReportDef] = {}


def register(*reports: ReportDef) -> None:
    for r in reports:
        if (r.scope, r.key) in _REGISTRY:
            raise ValueError(f"report {r.scope}:{r.key} registered twice")
        _REGISTRY[(r.scope, r.key)] = r


def catalog(scope: Scope) -> list[ReportDef]:
    _load()
    return [r for (s, _), r in _REGISTRY.items() if s == scope]


def get(scope: Scope, key: str) -> ReportDef | None:
    _load()
    return _REGISTRY.get((scope, key))


def _load() -> None:
    # Definitions register on import; importing here keeps the registry complete.
    import app.modules.platform_admin.reports
    import app.modules.reports.gym_reports  # noqa: F401
