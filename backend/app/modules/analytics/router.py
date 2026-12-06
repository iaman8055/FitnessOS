"""Peak-hour analytics (Phase 12): ``/gym/analytics`` for staff with attendance access and
``/me/crowd-insights`` for members. Both need the ``biometric_attendance`` plan feature, which
covers attendance analytics."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.core.resources import Resources, get_resources
from app.modules.analytics.schemas import CrowdInsightsOut, PeakHoursOut
from app.modules.analytics.service import AnalyticsService
from app.modules.attendance.permissions import ATTENDANCE_READ
from app.modules.members.me_router import member_self
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.security.context import RequestContext, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(ATTENDANCE_READ))]
Member = Annotated[RequestContext, Depends(member_self)]
_feature = [Depends(require_feature(F.BIOMETRIC_ATTENDANCE))]

router = APIRouter(tags=["analytics"], dependencies=_feature)
me_router = APIRouter(tags=["me"], dependencies=_feature)


@router.get("/peak-hours", response_model=PeakHoursOut)
async def peak_hours(
    ctx: Reader,
    res: Res,
    days: Annotated[Literal[7, 28, 56, 84, 182], Query()] = 28,
    branch_id: uuid.UUID | None = None,
) -> PeakHoursOut:
    """Hourly and daily attendance patterns for whole days ending yesterday, plus today so far."""
    return PeakHoursOut.model_validate(await AnalyticsService(res).peak_hours(ctx, days, branch_id))


@me_router.get("/crowd-insights", response_model=CrowdInsightsOut)
async def crowd_insights(ctx: Member, res: Res) -> CrowdInsightsOut:
    return CrowdInsightsOut.model_validate(await AnalyticsService(res).crowd(ctx))
