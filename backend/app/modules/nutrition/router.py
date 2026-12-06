"""Nutrition, targets and progress endpoints.

Fitness profile and body metrics are available on every plan; foods, targets, nutrition plans
and daily logging need the ``nutrition`` plan feature.
"""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel

from app.core.resources import Resources, get_resources
from app.modules.members.me_router import member_self
from app.modules.nutrition.models import BodyMetric, Food, NutritionTarget
from app.modules.nutrition.permissions import (
    NUTRITION_ASSIGN,
    NUTRITION_MANAGE,
    NUTRITION_PUBLISH,
    NUTRITION_READ,
    PROGRESS_READ,
    PROGRESS_RECORD,
)
from app.modules.nutrition.progress import ProgressService
from app.modules.nutrition.schemas import (
    BodyMetricIn,
    BodyMetricOut,
    CalcResultOut,
    FitnessProfileIn,
    FoodIn,
    FoodOut,
    FoodUpdate,
    MealLogIn,
    NutritionAssignBody,
    NutritionAssignmentOut,
    NutritionDayOut,
    NutritionDocIn,
    NutritionDuplicateBody,
    NutritionPlanCreate,
    NutritionPlanDetailOut,
    NutritionPlanOut,
    NutritionPlanUpdate,
    NutritionPublishBody,
    NutritionVersionOut,
    ProgressOut,
    TargetsCalcIn,
    TargetsIn,
    TargetsOut,
)
from app.modules.nutrition.service import NutritionService
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission

_feature = [Depends(require_feature(F.NUTRITION))]
progress_router = APIRouter(tags=["progress"])
targets_router = APIRouter(tags=["nutrition"], dependencies=_feature)
foods_router = APIRouter(tags=["nutrition"], dependencies=_feature)
plans_router = APIRouter(tags=["nutrition"], dependencies=_feature)
assignments_router = APIRouter(tags=["nutrition"], dependencies=_feature)
me_progress_router = APIRouter(tags=["me"])
me_nutrition_router = APIRouter(tags=["me"], dependencies=_feature)

Res = Annotated[Resources, Depends(get_resources)]
ProgressReader = Annotated[RequestContext, Depends(require_permission(PROGRESS_READ))]
ProgressWriter = Annotated[RequestContext, Depends(require_permission(PROGRESS_RECORD))]
Reader = Annotated[RequestContext, Depends(require_permission(NUTRITION_READ))]
Editor = Annotated[RequestContext, Depends(require_permission(NUTRITION_MANAGE))]
Publisher = Annotated[RequestContext, Depends(require_permission(NUTRITION_PUBLISH))]
Assigner = Annotated[RequestContext, Depends(require_permission(NUTRITION_ASSIGN))]
Member = Annotated[RequestContext, Depends(member_self)]


def _metric(m: BodyMetric) -> BodyMetricOut:
    return BodyMetricOut.model_validate(m, from_attributes=True)


def _targets(t: NutritionTarget | None) -> TargetsOut | None:
    return TargetsOut.model_validate(t, from_attributes=True) if t else None


def _day_out(d: dict[str, Any]) -> NutritionDayOut:
    return NutritionDayOut.model_validate({**d, "targets": _targets(d["targets"])})


def _progress(d: dict[str, Any]) -> ProgressOut:
    return ProgressOut(
        profile=d["profile"],
        metrics=[_metric(m) for m in d["metrics"]],
        bmi=d["bmi"],
        targets=_targets(d["targets"]),
    )


def _calc_out(result: Any, missing: list[str]) -> CalcResultOut:
    if result is None:
        return CalcResultOut(
            blocked=True,
            blocked_reasons=[f"Add {', '.join(missing)} first."],
            method=None,
            bmr=None,
            tdee=None,
            kcal=None,
            protein_g=None,
            carbs_g=None,
            fat_g=None,
            fiber_g=None,
            floor_applied=False,
            notes=[],
            version="",
            missing=missing,
        )
    d = result.to_dict()
    d.pop("inputs", None)
    return CalcResultOut(**d)


# --- member progress (staff/trainer) -------------------------------------------------------


@progress_router.get("/{member_id}/progress", response_model=ProgressOut)
async def member_progress(member_id: uuid.UUID, ctx: ProgressReader, res: Res) -> ProgressOut:
    return _progress(await ProgressService(res).overview(ctx, member_id))


@progress_router.put("/{member_id}/fitness-profile", response_model=ProgressOut)
async def save_profile(
    member_id: uuid.UUID, body: FitnessProfileIn, ctx: ProgressWriter, res: Res
) -> ProgressOut:
    svc = ProgressService(res)
    await svc.save_profile(ctx, member_id, body)
    return _progress(await svc.overview(ctx, member_id))


@progress_router.post(
    "/{member_id}/body-metrics", response_model=BodyMetricOut, status_code=status.HTTP_201_CREATED
)
async def add_metric(
    member_id: uuid.UUID, body: BodyMetricIn, ctx: ProgressWriter, res: Res
) -> BodyMetricOut:
    return _metric(await ProgressService(res).add_metric(ctx, member_id, body))


@progress_router.delete(
    "/{member_id}/body-metrics/{metric_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_metric(
    member_id: uuid.UUID, metric_id: uuid.UUID, ctx: ProgressWriter, res: Res
) -> None:
    await ProgressService(res).delete_metric(ctx, member_id, metric_id)


@targets_router.post("/{member_id}/targets/calculate", response_model=CalcResultOut)
async def calculate_targets(
    member_id: uuid.UUID, body: TargetsCalcIn, ctx: Reader, res: Res
) -> CalcResultOut:
    """Preview only: nothing is saved."""
    result, missing = await ProgressService(res).calculate(ctx, member_id, body)
    return _calc_out(result, missing)


@targets_router.put("/{member_id}/targets", response_model=TargetsOut)
async def save_targets(member_id: uuid.UUID, body: TargetsIn, ctx: Editor, res: Res) -> TargetsOut:
    t = await ProgressService(res).save_targets(ctx, member_id, body)
    out = _targets(t)
    assert out is not None
    return out


# --- member self-service -------------------------------------------------------------------


@me_progress_router.get("/progress", response_model=ProgressOut)
async def my_progress(ctx: Member, res: Res) -> ProgressOut:
    return _progress(await ProgressService(res).overview(ctx, None))


@me_progress_router.put("/fitness-profile", response_model=ProgressOut)
async def my_profile(body: FitnessProfileIn, ctx: Member, res: Res) -> ProgressOut:
    svc = ProgressService(res)
    await svc.save_profile(ctx, None, body)
    return _progress(await svc.overview(ctx, None))


@me_progress_router.post(
    "/body-metrics", response_model=BodyMetricOut, status_code=status.HTTP_201_CREATED
)
async def my_metric(body: BodyMetricIn, ctx: Member, res: Res) -> BodyMetricOut:
    return _metric(await ProgressService(res).add_metric(ctx, None, body))


@me_progress_router.delete("/body-metrics/{metric_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_metric(metric_id: uuid.UUID, ctx: Member, res: Res) -> None:
    await ProgressService(res).delete_metric(ctx, None, metric_id)


@me_nutrition_router.post("/targets/estimate", response_model=CalcResultOut)
async def my_estimate(body: TargetsCalcIn, ctx: Member, res: Res) -> CalcResultOut:
    result, missing = await ProgressService(res).calculate(ctx, None, body)
    return _calc_out(result, missing)


@me_nutrition_router.get("/nutrition/day", response_model=NutritionDayOut)
async def my_day(
    ctx: Member, res: Res, day: Annotated[date | None, Query(alias="date")] = None
) -> NutritionDayOut:
    return _day_out(await NutritionService(res).my_day(ctx, day))


@me_nutrition_router.put("/nutrition/day/{day}/meals/{meal_id}", response_model=NutritionDayOut)
async def log_meal(
    day: date, meal_id: uuid.UUID, body: MealLogIn, ctx: Member, res: Res
) -> NutritionDayOut:
    """Record what was eaten for one meal; returns the recalculated day."""
    return _day_out(await NutritionService(res).log_meal(ctx, day, meal_id, body))


@me_nutrition_router.delete("/nutrition/day/{day}/meals/{meal_id}", response_model=NutritionDayOut)
async def clear_meal(day: date, meal_id: uuid.UUID, ctx: Member, res: Res) -> NutritionDayOut:
    return _day_out(await NutritionService(res).clear_meal(ctx, day, meal_id))


# --- foods ---------------------------------------------------------------------------------


def _food(f: Food) -> FoodOut:
    return FoodOut(
        id=f.id,
        name=f.name,
        category=f.category,
        diet_tags=list(f.diet_tags),
        serving_name=f.serving_name,
        serving_grams=f.serving_grams,
        kcal=f.kcal,
        protein_g=f.protein_g,
        carbs_g=f.carbs_g,
        fat_g=f.fat_g,
        fiber_g=f.fiber_g,
        source="global" if f.gym_id is None else "custom",
        status=f.status,
    )


@foods_router.get("", response_model=list[FoodOut])
async def list_foods(
    ctx: Reader,
    res: Res,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=24)] = None,
    diet: Literal["veg", "vegan", "egg", "non_veg", "jain"] | None = None,
    source: Literal["global", "custom"] | None = None,
    include_archived: bool = False,
) -> list[FoodOut]:
    rows = await NutritionService(res).list_foods(
        ctx, q=q, category=category, diet=diet, source=source, include_archived=include_archived
    )
    return [_food(f) for f in rows]


@foods_router.post("", response_model=FoodOut, status_code=status.HTTP_201_CREATED)
async def create_food(body: FoodIn, ctx: Editor, res: Res) -> FoodOut:
    return _food(await NutritionService(res).save_food(ctx, None, body.model_dump()))


@foods_router.patch("/{food_id}", response_model=FoodOut)
async def update_food(food_id: uuid.UUID, body: FoodUpdate, ctx: Editor, res: Res) -> FoodOut:
    return _food(
        await NutritionService(res).save_food(ctx, food_id, body.model_dump(exclude_unset=True))
    )


# --- plans ---------------------------------------------------------------------------------


async def _detail(
    res: Resources, ctx: RequestContext, plan_id: uuid.UUID
) -> NutritionPlanDetailOut:
    return NutritionPlanDetailOut.model_validate(await NutritionService(res).detail(ctx, plan_id))


@plans_router.get("", response_model=list[NutritionPlanOut])
async def list_plans(
    ctx: Reader,
    res: Res,
    kind: Literal["template", "member"] | None = None,
    status_filter: Annotated[
        Literal["draft", "published", "archived"] | None, Query(alias="status")
    ] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    member_id: uuid.UUID | None = None,
) -> list[NutritionPlanOut]:
    rows = await NutritionService(res).list_plans(
        ctx, kind=kind, status=status_filter, q=q, member_id=member_id
    )
    return [NutritionPlanOut.model_validate(r) for r in rows]


@plans_router.post("", response_model=NutritionPlanDetailOut, status_code=status.HTTP_201_CREATED)
async def create_plan(body: NutritionPlanCreate, ctx: Editor, res: Res) -> NutritionPlanDetailOut:
    return await _detail(res, ctx, await NutritionService(res).create_plan(ctx, body.model_dump()))


@plans_router.get("/{plan_id}", response_model=NutritionPlanDetailOut)
async def get_plan(plan_id: uuid.UUID, ctx: Reader, res: Res) -> NutritionPlanDetailOut:
    return await _detail(res, ctx, plan_id)


@plans_router.patch("/{plan_id}", response_model=NutritionPlanDetailOut)
async def update_plan(
    plan_id: uuid.UUID, body: NutritionPlanUpdate, ctx: Editor, res: Res
) -> NutritionPlanDetailOut:
    await NutritionService(res).update_plan(ctx, plan_id, body.model_dump(exclude_unset=True))
    return await _detail(res, ctx, plan_id)


@plans_router.put("/{plan_id}/draft", response_model=NutritionPlanDetailOut)
async def save_draft(
    plan_id: uuid.UUID, body: NutritionDocIn, ctx: Editor, res: Res
) -> NutritionPlanDetailOut:
    await NutritionService(res).save_draft(ctx, plan_id, body)
    return await _detail(res, ctx, plan_id)


@plans_router.delete("/{plan_id}/draft", response_model=NutritionPlanDetailOut)
async def discard_draft(plan_id: uuid.UUID, ctx: Editor, res: Res) -> NutritionPlanDetailOut:
    await NutritionService(res).discard_draft(ctx, plan_id)
    return await _detail(res, ctx, plan_id)


@plans_router.post("/{plan_id}/publish", response_model=NutritionPlanDetailOut)
async def publish(
    plan_id: uuid.UUID, body: NutritionPublishBody, ctx: Publisher, res: Res
) -> NutritionPlanDetailOut:
    await NutritionService(res).publish(
        ctx, plan_id, body.change_note, body.move_active_assignments, body.ai_reviewed
    )
    return await _detail(res, ctx, plan_id)


@plans_router.post(
    "/{plan_id}/duplicate",
    response_model=NutritionPlanDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def duplicate(
    plan_id: uuid.UUID, body: NutritionDuplicateBody, ctx: Editor, res: Res
) -> NutritionPlanDetailOut:
    return await _detail(
        res,
        ctx,
        await NutritionService(res).duplicate(ctx, plan_id, body.name, body.kind, body.member_id),
    )


@plans_router.post("/{plan_id}/archive", response_model=NutritionPlanDetailOut)
async def archive(plan_id: uuid.UUID, ctx: Editor, res: Res) -> NutritionPlanDetailOut:
    await NutritionService(res).set_archived(ctx, plan_id, True)
    return await _detail(res, ctx, plan_id)


@plans_router.post("/{plan_id}/unarchive", response_model=NutritionPlanDetailOut)
async def unarchive(plan_id: uuid.UUID, ctx: Editor, res: Res) -> NutritionPlanDetailOut:
    await NutritionService(res).set_archived(ctx, plan_id, False)
    return await _detail(res, ctx, plan_id)


@plans_router.get("/{plan_id}/versions/{version_id}", response_model=NutritionVersionOut)
async def get_version(
    plan_id: uuid.UUID, version_id: uuid.UUID, ctx: Reader, res: Res
) -> NutritionVersionOut:
    return NutritionVersionOut.model_validate(
        await NutritionService(res).version(ctx, plan_id, version_id)
    )


# --- assignments ---------------------------------------------------------------------------


class NutritionAssignResult(BaseModel):
    assigned: int
    replaced: int


class NutritionEndBody(StrictModel):
    reason: str | None = None


@assignments_router.get("", response_model=list[NutritionAssignmentOut])
async def list_assignments(
    ctx: Reader, res: Res, member_id: uuid.UUID | None = None, plan_id: uuid.UUID | None = None
) -> list[NutritionAssignmentOut]:
    return [
        NutritionAssignmentOut.model_validate(r)
        for r in await NutritionService(res).assignments(ctx, member_id=member_id, plan_id=plan_id)
    ]


@assignments_router.post(
    "", response_model=NutritionAssignResult, status_code=status.HTTP_201_CREATED
)
async def assign(body: NutritionAssignBody, ctx: Assigner, res: Res) -> NutritionAssignResult:
    assigned, replaced = await NutritionService(res).assign(ctx, body.plan_id, body.member_ids)
    return NutritionAssignResult(assigned=assigned, replaced=replaced)


@assignments_router.post("/{assignment_id}/end", status_code=status.HTTP_204_NO_CONTENT)
async def end_assignment(
    assignment_id: uuid.UUID, body: NutritionEndBody, ctx: Assigner, res: Res
) -> None:
    await NutritionService(res).end_assignment(ctx, assignment_id, body.reason)


@me_nutrition_router.get("/foods", response_model=list[FoodOut])
async def my_foods(
    ctx: Member, res: Res, q: Annotated[str | None, Query(max_length=100)] = None
) -> list[FoodOut]:
    """Food search for logging 'something else' (library + this gym's custom foods)."""
    rows = await NutritionService(res).list_foods(
        ctx, q=q, category=None, diet=None, source=None, include_archived=False
    )
    return [_food(f) for f in rows]
