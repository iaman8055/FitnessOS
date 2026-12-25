"""AI-assisted drafts. Every route needs the ``ai_plans`` plan feature and ``ai.generate``;
workout drafts also need ``workouts``, nutrition drafts and meal swaps ``nutrition``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.resources import Resources, get_resources
from app.modules.ai_plans.onboarding import (
    DietChangeIn,
    MemberOnboardingIn,
    MemberOnboardingService,
    OnboardingStatusOut,
)
from app.modules.ai_plans.permissions import AI_GENERATE
from app.modules.ai_plans.schemas import (
    AiRequestOut,
    AiUsageOut,
    MealAlternativesRequest,
    NutritionDraftRequest,
    WorkoutDraftRequest,
)
from app.modules.ai_plans.service import AiService
from app.modules.members.me_router import member_self
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.security.context import RequestContext, require_permission

router = APIRouter(tags=["ai"], dependencies=[Depends(require_feature(F.AI_PLANS))])
Res = Annotated[Resources, Depends(get_resources)]
Generator = Annotated[RequestContext, Depends(require_permission(AI_GENERATE))]


async def _one(res: Resources, ctx: RequestContext, request_id: uuid.UUID) -> AiRequestOut:
    return AiRequestOut.model_validate(await AiService(res).get(ctx, request_id))


@router.get("/usage", response_model=AiUsageOut)
async def usage(ctx: Generator, res: Res) -> AiUsageOut:
    return AiUsageOut.model_validate(await AiService(res).usage(ctx))


@router.post("/workout-drafts", response_model=AiRequestOut, status_code=status.HTTP_202_ACCEPTED)
async def workout_draft(body: WorkoutDraftRequest, ctx: Generator, res: Res) -> AiRequestOut:
    """Queue a personal workout plan draft for a member. Poll the request until it finishes."""
    return await _one(res, ctx, await AiService(res).request_workout(ctx, body))


@router.post("/nutrition-drafts", response_model=AiRequestOut, status_code=status.HTTP_202_ACCEPTED)
async def nutrition_draft(body: NutritionDraftRequest, ctx: Generator, res: Res) -> AiRequestOut:
    """Queue a meal plan draft built on the member's targets, diet and restrictions."""
    return await _one(res, ctx, await AiService(res).request_nutrition(ctx, body))


@router.post(
    "/meal-alternatives", response_model=AiRequestOut, status_code=status.HTTP_202_ACCEPTED
)
async def meal_alternatives(
    body: MealAlternativesRequest, ctx: Generator, res: Res
) -> AiRequestOut:
    """Queue swap suggestions for one meal option; the result lists options to add to a draft."""
    return await _one(res, ctx, await AiService(res).request_alternatives(ctx, body))


@router.get("/requests", response_model=list[AiRequestOut])
async def list_requests(
    ctx: Generator,
    res: Res,
    member_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[AiRequestOut]:
    rows = await AiService(res).list_requests(ctx, member_id, limit)
    return [AiRequestOut.model_validate(r) for r in rows]


@router.get("/requests/{request_id}", response_model=AiRequestOut)
async def get_request(request_id: uuid.UUID, ctx: Generator, res: Res) -> AiRequestOut:
    return await _one(res, ctx, request_id)


# --- member onboarding (/me/onboarding) ----------------------------------------------------
# No plan-feature dependency here: the status tells the app whether plans can be generated.

me_router = APIRouter(tags=["me"])
MemberCtx = Annotated[RequestContext, Depends(member_self)]


@me_router.get("/onboarding", response_model=OnboardingStatusOut)
async def my_onboarding(ctx: MemberCtx, res: Res) -> OnboardingStatusOut:
    """Whether to show the first-run questionnaire, and progress of the member's own plans."""
    return await MemberOnboardingService(res).status(ctx)


@me_router.post(
    "/onboarding", response_model=OnboardingStatusOut, status_code=status.HTTP_202_ACCEPTED
)
async def start_onboarding(
    body: MemberOnboardingIn, ctx: MemberCtx, res: Res
) -> OnboardingStatusOut:
    """Save the member's answers and generate their workout and meal plans."""
    return await MemberOnboardingService(res).start(ctx, body)


@me_router.post(
    "/onboarding/retry", response_model=OnboardingStatusOut, status_code=status.HTTP_202_ACCEPTED
)
async def retry_onboarding(ctx: MemberCtx, res: Res) -> OnboardingStatusOut:
    return await MemberOnboardingService(res).retry(ctx)


@me_router.post(
    "/onboarding/diet", response_model=OnboardingStatusOut, status_code=status.HTTP_202_ACCEPTED
)
async def change_diet(body: DietChangeIn, ctx: MemberCtx, res: Res) -> OnboardingStatusOut:
    """Change food preferences and rebuild the member's own meal plan (see ``diet`` in the
    status for whether it's allowed now)."""
    return await MemberOnboardingService(res).change_diet(ctx, body)
