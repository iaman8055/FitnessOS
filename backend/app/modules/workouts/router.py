import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel

from app.core.resources import Resources, get_resources
from app.modules.members.me_router import member_self
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.modules.workouts.models import Exercise
from app.modules.workouts.permissions import (
    WORKOUTS_ASSIGN,
    WORKOUTS_MANAGE,
    WORKOUTS_PUBLISH,
    WORKOUTS_READ,
)
from app.modules.workouts.schemas import (
    Category,
    ExerciseCreate,
    ExerciseOut,
    ExerciseTutorialOut,
    ExerciseUpdate,
    MyWorkoutOut,
    PlanKind,
    PlanStatus,
    WorkoutAssignBody,
    WorkoutAssignmentOut,
    WorkoutAssignResult,
    WorkoutCompleteBody,
    WorkoutDuplicateBody,
    WorkoutEndBody,
    WorkoutLogOut,
    WorkoutPlanCreate,
    WorkoutPlanDetailOut,
    WorkoutPlanDocIn,
    WorkoutPlanOut,
    WorkoutPlanUpdate,
    WorkoutPublishBody,
    WorkoutSetIn,
    WorkoutVersionOut,
)
from app.modules.workouts.service import WorkoutService
from app.modules.workouts.tutorials import exercise_tutorial
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission

_feature = [Depends(require_feature(F.WORKOUTS))]
exercises_router = APIRouter(tags=["exercises"], dependencies=_feature)
plans_router = APIRouter(tags=["workout-plans"], dependencies=_feature)
assignments_router = APIRouter(tags=["workout-plans"], dependencies=_feature)
me_router = APIRouter(tags=["me"], dependencies=_feature)

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(WORKOUTS_READ))]
Editor = Annotated[RequestContext, Depends(require_permission(WORKOUTS_MANAGE))]
Publisher = Annotated[RequestContext, Depends(require_permission(WORKOUTS_PUBLISH))]
Assigner = Annotated[RequestContext, Depends(require_permission(WORKOUTS_ASSIGN))]
Member = Annotated[RequestContext, Depends(member_self)]


def _exercise(e: Exercise) -> ExerciseOut:
    return ExerciseOut(
        id=e.id,
        name=e.name,
        category=e.category,
        primary_muscle=e.primary_muscle,
        secondary_muscles=list(e.secondary_muscles),
        equipment=list(e.equipment),
        difficulty=e.difficulty,
        is_unilateral=e.is_unilateral,
        instructions=list(e.instructions),
        video_url=e.video_url,
        source="global" if e.gym_id is None else "custom",
        status=e.status,
    )


# --- exercise library ----------------------------------------------------------------------


@exercises_router.get("", response_model=list[ExerciseOut])
async def list_exercises(
    ctx: Reader,
    res: Res,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Category | None = None,
    muscle: Annotated[str | None, Query(max_length=40)] = None,
    equipment: Annotated[str | None, Query(max_length=40)] = None,
    source: Literal["global", "custom"] | None = None,
    include_archived: bool = False,
) -> list[ExerciseOut]:
    rows = await WorkoutService(res).list_exercises(
        ctx,
        q=q,
        category=category,
        muscle=muscle,
        equipment=equipment,
        source=source,
        include_archived=include_archived,
    )
    return [_exercise(e) for e in rows]


@exercises_router.post("", response_model=ExerciseOut, status_code=status.HTTP_201_CREATED)
async def create_exercise(body: ExerciseCreate, ctx: Editor, res: Res) -> ExerciseOut:
    return _exercise(await WorkoutService(res).create_exercise(ctx, body.model_dump()))


@exercises_router.patch("/{exercise_id}", response_model=ExerciseOut)
async def update_exercise(
    exercise_id: uuid.UUID, body: ExerciseUpdate, ctx: Editor, res: Res
) -> ExerciseOut:
    return _exercise(
        await WorkoutService(res).update_exercise(
            ctx, exercise_id, body.model_dump(exclude_unset=True)
        )
    )


# --- plans ---------------------------------------------------------------------------------


@plans_router.get("", response_model=list[WorkoutPlanOut])
async def list_plans(
    ctx: Reader,
    res: Res,
    kind: PlanKind | None = None,
    status_filter: Annotated[PlanStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    member_id: uuid.UUID | None = None,
) -> list[WorkoutPlanOut]:
    rows = await WorkoutService(res).list_plans(
        ctx, kind=kind, status=status_filter, q=q, member_id=member_id
    )
    return [WorkoutPlanOut.model_validate(r) for r in rows]


async def _detail(res: Resources, ctx: RequestContext, plan_id: uuid.UUID) -> WorkoutPlanDetailOut:
    return WorkoutPlanDetailOut.model_validate(await WorkoutService(res).detail(ctx, plan_id))


@plans_router.post("", response_model=WorkoutPlanDetailOut, status_code=status.HTTP_201_CREATED)
async def create_plan(body: WorkoutPlanCreate, ctx: Editor, res: Res) -> WorkoutPlanDetailOut:
    plan_id = await WorkoutService(res).create_plan(ctx, body.model_dump())
    return await _detail(res, ctx, plan_id)


@plans_router.get("/{plan_id}", response_model=WorkoutPlanDetailOut)
async def get_plan(plan_id: uuid.UUID, ctx: Reader, res: Res) -> WorkoutPlanDetailOut:
    return await _detail(res, ctx, plan_id)


@plans_router.patch("/{plan_id}", response_model=WorkoutPlanDetailOut)
async def update_plan(
    plan_id: uuid.UUID, body: WorkoutPlanUpdate, ctx: Editor, res: Res
) -> WorkoutPlanDetailOut:
    await WorkoutService(res).update_plan(ctx, plan_id, body.model_dump(exclude_unset=True))
    return await _detail(res, ctx, plan_id)


@plans_router.put("/{plan_id}/draft", response_model=WorkoutPlanDetailOut)
async def save_draft(
    plan_id: uuid.UUID, body: WorkoutPlanDocIn, ctx: Editor, res: Res
) -> WorkoutPlanDetailOut:
    await WorkoutService(res).save_draft(ctx, plan_id, body)
    return await _detail(res, ctx, plan_id)


@plans_router.delete("/{plan_id}/draft", response_model=WorkoutPlanDetailOut)
async def discard_draft(plan_id: uuid.UUID, ctx: Editor, res: Res) -> WorkoutPlanDetailOut:
    await WorkoutService(res).discard_draft(ctx, plan_id)
    return await _detail(res, ctx, plan_id)


class WorkoutPublishOut(WorkoutPlanDetailOut):
    moved_assignments: int


@plans_router.post("/{plan_id}/publish", response_model=WorkoutPublishOut)
async def publish(
    plan_id: uuid.UUID, body: WorkoutPublishBody, ctx: Publisher, res: Res
) -> WorkoutPublishOut:
    moved = await WorkoutService(res).publish(
        ctx, plan_id, body.change_note, body.move_active_assignments, body.ai_reviewed
    )
    detail = await _detail(res, ctx, plan_id)
    return WorkoutPublishOut(**detail.model_dump(), moved_assignments=moved)


@plans_router.post(
    "/{plan_id}/duplicate", response_model=WorkoutPlanDetailOut, status_code=status.HTTP_201_CREATED
)
async def duplicate(
    plan_id: uuid.UUID, body: WorkoutDuplicateBody, ctx: Editor, res: Res
) -> WorkoutPlanDetailOut:
    new_id = await WorkoutService(res).duplicate(ctx, plan_id, body.name, body.kind, body.member_id)
    return await _detail(res, ctx, new_id)


@plans_router.post("/{plan_id}/archive", response_model=WorkoutPlanDetailOut)
async def archive(plan_id: uuid.UUID, ctx: Editor, res: Res) -> WorkoutPlanDetailOut:
    await WorkoutService(res).set_archived(ctx, plan_id, True)
    return await _detail(res, ctx, plan_id)


@plans_router.post("/{plan_id}/unarchive", response_model=WorkoutPlanDetailOut)
async def unarchive(plan_id: uuid.UUID, ctx: Editor, res: Res) -> WorkoutPlanDetailOut:
    await WorkoutService(res).set_archived(ctx, plan_id, False)
    return await _detail(res, ctx, plan_id)


@plans_router.get("/{plan_id}/versions/{version_id}", response_model=WorkoutVersionOut)
async def get_version(
    plan_id: uuid.UUID, version_id: uuid.UUID, ctx: Reader, res: Res
) -> WorkoutVersionOut:
    return await WorkoutService(res).version(ctx, plan_id, version_id)


# --- assignments ---------------------------------------------------------------------------


@assignments_router.get("", response_model=list[WorkoutAssignmentOut])
async def list_assignments(
    ctx: Reader,
    res: Res,
    member_id: uuid.UUID | None = None,
    plan_id: uuid.UUID | None = None,
    active_only: bool = False,
) -> list[WorkoutAssignmentOut]:
    rows = await WorkoutService(res).assignments(
        ctx, member_id=member_id, plan_id=plan_id, active_only=active_only
    )
    return [WorkoutAssignmentOut.model_validate(r) for r in rows]


@assignments_router.post(
    "", response_model=WorkoutAssignResult, status_code=status.HTTP_201_CREATED
)
async def assign(body: WorkoutAssignBody, ctx: Assigner, res: Res) -> WorkoutAssignResult:
    assigned, replaced = await WorkoutService(res).assign(
        ctx, body.plan_id, body.member_ids, body.starts_on
    )
    return WorkoutAssignResult(assigned=assigned, replaced=replaced)


@assignments_router.post("/{assignment_id}/end", status_code=status.HTTP_204_NO_CONTENT)
async def end_assignment(
    assignment_id: uuid.UUID, body: WorkoutEndBody, ctx: Assigner, res: Res
) -> None:
    await WorkoutService(res).end_assignment(ctx, assignment_id, body.reason)


# --- member self-service -------------------------------------------------------------------


class MyWorkoutPlanResponse(BaseModel):
    workout: MyWorkoutOut | None


@me_router.get("/plan", response_model=MyWorkoutPlanResponse)
async def my_plan(ctx: Member, res: Res) -> MyWorkoutPlanResponse:
    data = await WorkoutService(res).my_workout(ctx)
    return MyWorkoutPlanResponse(workout=MyWorkoutOut.model_validate(data) if data else None)


@me_router.get("/exercises/{exercise_id}/tutorial", response_model=ExerciseTutorialOut)
async def my_exercise_tutorial(
    exercise_id: uuid.UUID, ctx: Member, res: Res
) -> ExerciseTutorialOut:
    """How to do an exercise: steps, muscles, equipment and a tutorial video (if available)."""
    return ExerciseTutorialOut.model_validate(await exercise_tutorial(res, ctx, exercise_id))


class WorkoutStartBody(StrictModel):
    day_id: uuid.UUID


@me_router.post("/logs", response_model=WorkoutLogOut, status_code=status.HTTP_201_CREATED)
async def start_workout(body: WorkoutStartBody, ctx: Member, res: Res) -> WorkoutLogOut:
    return WorkoutLogOut.model_validate(await WorkoutService(res).start_log(ctx, body.day_id))


@me_router.put("/logs/{log_id}/sets", response_model=WorkoutLogOut)
async def log_set(log_id: uuid.UUID, body: WorkoutSetIn, ctx: Member, res: Res) -> WorkoutLogOut:
    return WorkoutLogOut.model_validate(await WorkoutService(res).log_set(ctx, log_id, body))


@me_router.delete("/logs/{log_id}/sets/{day_exercise_id}/{set_no}", response_model=WorkoutLogOut)
async def delete_set(
    log_id: uuid.UUID, day_exercise_id: uuid.UUID, set_no: int, ctx: Member, res: Res
) -> WorkoutLogOut:
    return WorkoutLogOut.model_validate(
        await WorkoutService(res).delete_set(ctx, log_id, day_exercise_id, set_no)
    )


@me_router.post("/logs/{log_id}/complete", response_model=WorkoutLogOut)
async def complete_workout(
    log_id: uuid.UUID, body: WorkoutCompleteBody, ctx: Member, res: Res
) -> WorkoutLogOut:
    return WorkoutLogOut.model_validate(
        await WorkoutService(res).finish_log(
            ctx, log_id, complete=True, effort=body.perceived_effort, notes=body.notes
        )
    )


@me_router.post("/logs/{log_id}/abandon", response_model=WorkoutLogOut)
async def abandon_workout(log_id: uuid.UUID, ctx: Member, res: Res) -> WorkoutLogOut:
    return WorkoutLogOut.model_validate(
        await WorkoutService(res).finish_log(ctx, log_id, complete=False, effort=None, notes=None)
    )


@me_router.get("/logs", response_model=list[WorkoutLogOut])
async def history(
    ctx: Member, res: Res, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[WorkoutLogOut]:
    return [
        WorkoutLogOut.model_validate(x) for x in await WorkoutService(res).my_history(ctx, limit)
    ]
