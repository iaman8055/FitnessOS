"""Report catalog, on-screen queries and export jobs (Phase 16, ADR-040)."""

import asyncio
import re
import uuid
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.reports import registry
from app.modules.reports.models import ReportExport
from app.modules.reports.permissions import REPORTS_EXPORT
from app.modules.reports.registry import ReportDef, ReportResult, RunScope, Scope
from app.modules.reports.render import render_csv, render_pdf
from app.modules.reports.schemas import (
    ExportCreate,
    ExportOut,
    FilterOption,
    ReportCatalogOut,
    ReportColumnOut,
    ReportDataOut,
    ReportDefOut,
    ReportFilterOut,
    ReportQuery,
    SummaryOut,
)
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.tenants.models import Gym
from app.security.context import RequestContext

logger = structlog.stdlib.get_logger(__name__)

REPORTS_READ = "reports.read"
EXPORT_TTL = timedelta(hours=24)
MAX_OPEN_EXPORTS = 3
CONTENT_TYPES = {"csv": "text/csv; charset=utf-8", "pdf": "application/pdf"}


def _columns(r: ReportDef) -> list[ReportColumnOut]:
    return [
        ReportColumnOut(key=c.key, label=c.label, kind=c.kind, currency_key=c.currency_key)
        for c in r.columns
    ]


class ReportService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- context helpers -------------------------------------------------------------------

    def _db(
        self, scope: Scope, gym_id: uuid.UUID | None
    ) -> AbstractAsyncContextManager[AsyncSession]:
        if scope == "platform":
            return self.res.platform_db.global_transaction()
        assert gym_id is not None
        return self.res.db.tenant_transaction(gym_id)

    async def _gym(self, gym_id: uuid.UUID) -> Gym:
        async with self.res.db.tenant_transaction(gym_id) as s:
            return await s.get_one(Gym, gym_id)

    async def _check(self, scope: Scope, ctx: RequestContext, report: ReportDef) -> None:
        if scope == "gym" and report.advanced:
            ents = await EntitlementService(self.res).get(ctx.tenant_id)
            if not ents.enabled(F.ADVANCED_REPORTS.value):
                from app.modules.subscriptions.entitlements import FeatureNotInPlanError

                raise FeatureNotInPlanError(F.ADVANCED_REPORTS.value)

    def _report(self, scope: Scope, key: str) -> ReportDef:
        report = registry.get(scope, key)
        if report is None:
            raise NotFoundError("Report not found")
        return report

    async def _run_scope(self, scope: Scope, ctx: RequestContext) -> tuple[RunScope, ZoneInfo]:
        if scope == "platform":
            return RunScope(None, ctx.user_id, None, utcnow().date()), ZoneInfo("UTC")
        gym = await self._gym(ctx.tenant_id)
        return (
            RunScope(ctx.tenant_id, ctx.user_id, ctx.branch_scope, local_today(gym.timezone)),
            ZoneInfo(gym.timezone),
        )

    @staticmethod
    def _branch_allowed(run: RunScope, p: registry.ParsedParams) -> None:
        branch = p.uuid("branch_id")
        if branch is not None and run.branch_scope is not None and branch not in run.branch_scope:
            raise ForbiddenError("That branch is outside your access")

    # --- catalog --------------------------------------------------------------------------

    async def catalog(self, scope: Scope, ctx: RequestContext) -> ReportCatalogOut:
        advanced_ok = True
        tz = "UTC"
        options: dict[str, list[FilterOption]] = {}
        if scope == "gym":
            ents = await EntitlementService(self.res).get(ctx.tenant_id)
            advanced_ok = ents.enabled(F.ADVANCED_REPORTS.value)
            options, tz = await self._gym_options(ctx)
        else:
            options = await self._platform_options()
        reports = []
        for r in registry.catalog(scope):
            available = advanced_ok or not r.advanced
            reports.append(
                ReportDefOut(
                    key=r.key,
                    category=r.category,
                    title=r.title,
                    description=r.description,
                    columns=_columns(r),
                    filters=[
                        ReportFilterOut(
                            key=f.key,
                            label=f.label,
                            kind=f.kind,
                            options=(
                                [FilterOption(value=v, label=lbl) for v, lbl in f.options]
                                if f.kind == "select"
                                else options.get(f.kind, [])
                            ),
                            default=f.default,
                            required=f.required,
                            default_days=f.default_days,
                        )
                        for f in r.filters
                    ],
                    advanced=r.advanced,
                    available=available,
                    unavailable_reason=None
                    if available
                    else "Part of Advanced reports. Upgrade the plan to use it.",
                    pdf=r.pdf,
                    default_sort=r.default_sort,
                    default_desc=r.default_desc,
                )
            )
        can_export = scope == "platform" or ctx.has(REPORTS_EXPORT)
        return ReportCatalogOut(reports=reports, can_export=can_export, timezone=tz)

    async def _gym_options(self, ctx: RequestContext) -> tuple[dict[str, list[FilterOption]], str]:
        from app.modules.auth.models import User
        from app.modules.memberships.models import MembershipPlan
        from app.modules.tenants.models import Branch, GymUser

        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            bq = select(Branch.id, Branch.name).where(Branch.gym_id == ctx.tenant_id)
            if ctx.branch_scope is not None:
                bq = bq.where(Branch.id.in_(ctx.branch_scope))
            branches = (await s.execute(bq.order_by(Branch.name))).tuples().all()
            plans = (
                (
                    await s.execute(
                        select(MembershipPlan.id, MembershipPlan.name)
                        .where(MembershipPlan.gym_id == ctx.tenant_id)
                        .order_by(MembershipPlan.name)
                    )
                )
                .tuples()
                .all()
            )
            staff = (
                (
                    await s.execute(
                        select(GymUser.id, User.full_name)
                        .join(User, User.id == GymUser.user_id)
                        .where(
                            GymUser.gym_id == ctx.tenant_id,
                            GymUser.kind.in_(("owner", "staff", "trainer")),
                        )
                        .order_by(User.full_name)
                    )
                )
                .tuples()
                .all()
            )
        return (
            {
                "branch": [FilterOption(value=str(i), label=n) for i, n in branches],
                "membership_plan": [FilterOption(value=str(i), label=n) for i, n in plans],
                "staff": [FilterOption(value=str(i), label=n) for i, n in staff],
            },
            gym.timezone,
        )

    async def _platform_options(self) -> dict[str, list[FilterOption]]:
        from app.modules.subscriptions.models import SaasPlan

        async with self.res.platform_db.global_transaction() as s:
            plans = (
                (await s.execute(select(SaasPlan.id, SaasPlan.name).order_by(SaasPlan.sort_order)))
                .tuples()
                .all()
            )
        return {"saas_plan": [FilterOption(value=str(i), label=n) for i, n in plans]}

    # --- on-screen query ------------------------------------------------------------------

    async def query(
        self, scope: Scope, ctx: RequestContext, key: str, q: ReportQuery
    ) -> ReportDataOut:
        report = self._report(scope, key)
        await self._check(scope, ctx, report)
        run, _ = await self._run_scope(scope, ctx)
        parsed = registry.parse_params(report, q.params, run.today)
        self._branch_allowed(run, parsed)
        result = await report.run(self.res, run, parsed)
        desc = q.desc if q.desc is not None else report.default_desc
        sort = q.sort or report.default_sort
        rows = registry.sort_rows(report, result.rows, sort, desc)
        start = (q.page - 1) * q.page_size
        return ReportDataOut(
            key=report.key,
            title=report.title,
            params=parsed.values,
            columns=_columns(report),
            rows=rows[start : start + q.page_size],
            total=len(rows),
            page=q.page,
            page_size=q.page_size,
            sort=sort,
            desc=desc,
            summary=[
                SummaryOut(label=x.label, value=x.value, kind=x.kind, currency=x.currency)
                for x in result.summary
            ],
            currency=result.currency,
            truncated=result.truncated,
            notes=result.notes,
            generated_at=utcnow(),
        )

    # --- exports --------------------------------------------------------------------------

    def _out(self, e: ReportExport) -> ExportOut:
        report = registry.get(e.scope, e.report_key)  # type: ignore[arg-type]
        url = None
        if e.status == "ready" and e.object_key and e.expires_at and e.expires_at > utcnow():
            url = self.res.storage.presign_get(
                e.object_key, expires=600, filename=_filename(e), attachment=True
            )
        return ExportOut(
            id=e.id,
            report_key=e.report_key,
            report_title=report.title if report else e.report_key,
            format=e.format,
            params=dict(e.params),
            status=e.status,
            row_count=e.row_count,
            size_bytes=e.size_bytes,
            error=e.error,
            created_at=e.created_at,
            finished_at=e.finished_at,
            expires_at=e.expires_at,
            download_url=url,
        )

    async def create_export(
        self, scope: Scope, ctx: RequestContext, key: str, body: ExportCreate
    ) -> ExportOut:
        report = self._report(scope, key)
        await self._check(scope, ctx, report)
        if body.format == "pdf" and not report.pdf:
            raise ValidationFailedError("This report is available as CSV only", field="format")
        run, _ = await self._run_scope(scope, ctx)
        parsed = registry.parse_params(report, body.params, run.today)
        self._branch_allowed(run, parsed)
        gym_id = ctx.tenant_id if scope == "gym" else None
        async with self._db(scope, gym_id) as s:
            open_count = await s.scalar(
                select(func.count()).where(
                    ReportExport.scope == scope,
                    ReportExport.gym_id == gym_id if gym_id else ReportExport.gym_id.is_(None),
                    ReportExport.requested_by == ctx.user_id,
                    ReportExport.status.in_(("queued", "running")),
                )
            )
            if (open_count or 0) >= MAX_OPEN_EXPORTS:
                raise ConflictError(
                    "You already have exports being prepared. Wait for them to finish.",
                    code="TOO_MANY_EXPORTS",
                )
            e = ReportExport(
                gym_id=gym_id,
                scope=scope,
                report_key=report.key,
                format=body.format,
                params=parsed.values,
                sort=body.sort,
                sort_desc=body.desc,
                branch_scope=list(ctx.branch_scope) if ctx.branch_scope is not None else None,
                status="queued",
                requested_by=ctx.user_id,
            )
            s.add(e)
            await s.flush()
            await s.refresh(e)
            out = self._out(e)
        await self._enqueue(e.id, gym_id)
        return out

    async def _enqueue(self, export_id: uuid.UUID, gym_id: uuid.UUID | None) -> None:
        from app.background_tasks.celery_app import celery_app

        try:
            await asyncio.to_thread(
                celery_app.send_task,
                "reports.export",
                args=[str(export_id), str(gym_id) if gym_id else None],
                queue="reports",
            )
        except Exception:  # broker down: the sweeper picks queued rows up later
            logger.exception("report_export_enqueue_failed", export_id=str(export_id))

    async def list_exports(self, scope: Scope, ctx: RequestContext) -> list[ExportOut]:
        gym_id = ctx.tenant_id if scope == "gym" else None
        async with self._db(scope, gym_id) as s:
            rows = list(
                await s.scalars(
                    select(ReportExport)
                    .where(
                        ReportExport.scope == scope,
                        ReportExport.gym_id == gym_id if gym_id else ReportExport.gym_id.is_(None),
                        ReportExport.requested_by == ctx.user_id,
                        ReportExport.created_at >= utcnow() - timedelta(days=7),
                    )
                    .order_by(ReportExport.created_at.desc())
                    .limit(30)
                )
            )
        return [self._out(e) for e in rows]

    async def get_export(
        self, scope: Scope, ctx: RequestContext, export_id: uuid.UUID
    ) -> ExportOut:
        gym_id = ctx.tenant_id if scope == "gym" else None
        async with self._db(scope, gym_id) as s:
            e = await s.get(ReportExport, export_id)
            if e is None or e.scope != scope or e.gym_id != gym_id or e.requested_by != ctx.user_id:
                raise NotFoundError("Export not found")
            return self._out(e)

    # --- worker ---------------------------------------------------------------------------

    async def process(self, export_id: uuid.UUID, gym_id: uuid.UUID | None) -> str:
        scope: Scope = "gym" if gym_id else "platform"
        now = utcnow()
        async with self._db(scope, gym_id) as s:
            claimed = await s.execute(
                update(ReportExport)
                .where(ReportExport.id == export_id, ReportExport.status == "queued")
                .values(status="running", started_at=now)
                .returning(ReportExport.id)
            )
            if claimed.first() is None:
                return "skipped"
            e = await s.get_one(ReportExport, export_id)
            key, fmt, params = e.report_key, e.format, dict(e.params)
            sort, desc, user_id = e.sort, e.sort_desc, e.requested_by
            branch_scope = tuple(e.branch_scope) if e.branch_scope is not None else None
        try:
            report = self._report(scope, key)
            if gym_id is not None:
                gym = await self._gym(gym_id)
                tz, org = ZoneInfo(gym.timezone), gym.name
                today = local_today(gym.timezone)
            else:
                tz, org, today = ZoneInfo("UTC"), "FitnessOS platform", now.date()
            run = RunScope(gym_id, user_id or uuid.UUID(int=0), branch_scope, today)
            parsed = registry.parse_params(report, params, today)
            result = await report.run(self.res, run, parsed)
            result.rows = registry.sort_rows(
                report,
                result.rows,
                sort or report.default_sort,
                desc if desc is not None else report.default_desc,
            )
            data = (
                render_csv(report, result, tz)
                if fmt == "csv"
                else await asyncio.to_thread(
                    render_pdf,
                    report,
                    result,
                    tz,
                    org_name=org,
                    filters_text=_filters_text(report, params, result),
                    generated_at=now,
                )
            )
            object_key = f"exports/{gym_id or 'platform'}/{export_id}/{_slug(report.title)}.{fmt}"
            await self.res.storage.put(object_key, data, content_type=CONTENT_TYPES[fmt])
        except Exception as exc:
            logger.exception("report_export_failed", export_id=str(export_id))
            message = (
                exc.detail
                if isinstance(exc, ValidationFailedError)
                else "The export failed. Try again, or narrow the filters."
            )
            await self._finish(scope, gym_id, export_id, status="failed", error=message)
            return "failed"
        await self._finish(
            scope,
            gym_id,
            export_id,
            status="ready",
            object_key=object_key,
            size_bytes=len(data),
            row_count=len(result.rows),
            expires_at=utcnow() + EXPORT_TTL,
        )
        return "ready"

    async def _finish(
        self, scope: Scope, gym_id: uuid.UUID | None, export_id: uuid.UUID, **values: Any
    ) -> None:
        async with self._db(scope, gym_id) as s:
            await s.execute(
                update(ReportExport)
                .where(ReportExport.id == export_id)
                .values(finished_at=utcnow(), **values)
            )


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "report"


def _filename(e: ReportExport) -> str:
    report = registry.get(e.scope, e.report_key)  # type: ignore[arg-type]
    title = _slug(report.title if report else e.report_key)
    stamp = (e.finished_at or e.created_at).strftime("%Y%m%d")
    return f"{title}-{stamp}.{e.format}"


def _filters_text(report: ReportDef, params: dict[str, str], result: ReportResult) -> str:
    parts = []
    if params.get("from") and params.get("to"):
        parts.append(f"{params['from']} to {params['to']}")
    for f in report.filters:
        if f.kind == "date_range" or f.key not in params:
            continue
        value = params[f.key]
        label = dict(f.options).get(value, value if f.kind == "select" else "selected")
        parts.append(f"{f.label}: {label}")
    return " · ".join(parts) or "All records"


__all__ = ["ReportResult", "ReportService"]
