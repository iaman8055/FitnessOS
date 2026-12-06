"""Report API (Phase 16, ADR-040).

Gym: ``reports.read`` to view, ``reports.export`` to download; advanced reports also need the
``advanced_reports`` plan feature. Platform: platform admins only.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.resources import Resources, get_resources
from app.modules.reports.permissions import REPORTS_EXPORT
from app.modules.reports.schemas import (
    ExportCreate,
    ExportOut,
    ReportCatalogOut,
    ReportDataOut,
    ReportQuery,
)
from app.modules.reports.service import REPORTS_READ, ReportService
from app.security.context import RequestContext, platform_admin, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(REPORTS_READ))]
Exporter = Annotated[RequestContext, Depends(require_permission(REPORTS_EXPORT))]
Admin = Annotated[RequestContext, Depends(platform_admin)]

gym_router = APIRouter(tags=["reports"])
platform_router = APIRouter(tags=["reports"])


@gym_router.get("/report-catalog", response_model=ReportCatalogOut)
async def gym_catalog(ctx: Reader, res: Res) -> ReportCatalogOut:
    return await ReportService(res).catalog("gym", ctx)


@gym_router.post("/report-catalog/{key}/query", response_model=ReportDataOut)
async def gym_query(key: str, body: ReportQuery, ctx: Reader, res: Res) -> ReportDataOut:
    return await ReportService(res).query("gym", ctx, key, body)


@gym_router.post(
    "/report-catalog/{key}/exports",
    response_model=ExportOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def gym_export(key: str, body: ExportCreate, ctx: Exporter, res: Res) -> ExportOut:
    return await ReportService(res).create_export("gym", ctx, key, body)


@gym_router.get("/report-exports", response_model=list[ExportOut])
async def gym_exports(ctx: Exporter, res: Res) -> list[ExportOut]:
    return await ReportService(res).list_exports("gym", ctx)


@gym_router.get("/report-exports/{export_id}", response_model=ExportOut)
async def gym_export_get(export_id: uuid.UUID, ctx: Exporter, res: Res) -> ExportOut:
    return await ReportService(res).get_export("gym", ctx, export_id)


@platform_router.get("/report-catalog", response_model=ReportCatalogOut)
async def platform_catalog(ctx: Admin, res: Res) -> ReportCatalogOut:
    return await ReportService(res).catalog("platform", ctx)


@platform_router.post("/report-catalog/{key}/query", response_model=ReportDataOut)
async def platform_query(key: str, body: ReportQuery, ctx: Admin, res: Res) -> ReportDataOut:
    return await ReportService(res).query("platform", ctx, key, body)


@platform_router.post(
    "/report-catalog/{key}/exports",
    response_model=ExportOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def platform_export(key: str, body: ExportCreate, ctx: Admin, res: Res) -> ExportOut:
    return await ReportService(res).create_export("platform", ctx, key, body)


@platform_router.get("/report-exports", response_model=list[ExportOut])
async def platform_exports(ctx: Admin, res: Res) -> list[ExportOut]:
    return await ReportService(res).list_exports("platform", ctx)


@platform_router.get("/report-exports/{export_id}", response_model=ExportOut)
async def platform_export_get(export_id: uuid.UUID, ctx: Admin, res: Res) -> ExportOut:
    return await ReportService(res).get_export("platform", ctx, export_id)
