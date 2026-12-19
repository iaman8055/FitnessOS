"""Domain checks on model output, and conversion into the normal plan documents.

Schema validation (Pydantic) catches shape errors; these rules catch unsafe or ungrounded
content. Any failure produces plain-English messages that are fed back to the model once for a
repair attempt and are shown to the trainer if the request finally fails.
"""

from typing import Any

from app.modules.ai_plans.schemas import (
    AiAlternatives,
    AiNutritionPlan,
    AiOption,
    AiWorkoutPlan,
    NutritionDraftRequest,
    WorkoutDraftRequest,
)
from app.modules.nutrition.models import Food
from app.modules.nutrition.schemas import NutritionDocIn
from app.modules.workouts.schemas import WorkoutPlanDocIn

# Tolerances are a little wider than what the prompt asks for.
DAY_KCAL_TOLERANCE = 0.10
MIN_PROTEIN_SHARE = 0.90
ALT_KCAL_TOLERANCE = 0.15
ALT_MIN_PROTEIN_SHARE = 0.80
MAX_SETS_PER_DAY = 30


def option_macros(items: list[tuple[Food, float]]) -> tuple[float, float]:
    kcal = sum(float(f.kcal) * g / 100 for f, g in items)
    protein = sum(float(f.protein_g) * g / 100 for f, g in items)
    return kcal, protein


# --- portion fitting -----------------------------------------------------------------------
# LLMs pick sensible food combinations but are poor at the arithmetic behind portion sizes. The
# server knows every food's exact macros, so it rescales grams before validation: the planned
# options to the day's calorie target, each alternative to its planned option. Bounded so a badly
# composed plan still fails validation instead of being stretched into absurd portions.

FIT_MIN_SCALE = 0.6  # whole-day rescale of the planned options
FIT_MAX_SCALE = 1.6
ALT_FIT_MIN_SCALE = 0.4  # an alternative matched to its (possibly small) planned option
ALT_FIT_MAX_SCALE = 2.0
# An alternative this far below its planned option's protein gets its foods rebalanced (more of
# the protein-dense ones, less of the rest, same calories), aiming just above the check's floor.
REBALANCE_BELOW = 0.88
REBALANCE_AIM = 0.92
REBALANCE_MIN = 0.3  # the other foods keep at least 30% of their amount
REBALANCE_MAX = 3.0  # protein foods at most triple


def _round_grams(grams: float) -> int:
    # 5 g steps read naturally for real portions; small amounts (snacks, oil, sugar) need 1 g.
    step = 5 if grams >= 50 else 1
    return min(1000, max(5, round(grams / step) * step))


def _macros(option: AiOption, by_ref: dict[str, Any]) -> tuple[float, float] | None:
    """(kcal, protein g) of an option, or None if any ref is unknown (validation reports it)."""
    kcal = protein = 0.0
    for item in option.items:
        food = by_ref.get(item.ref)
        if food is None:
            return None
        kcal += float(food.kcal) * item.grams / 100
        protein += float(food.protein_g) * item.grams / 100
    return kcal, protein


def _scaled(
    option: AiOption, factor: float, lo: float = FIT_MIN_SCALE, hi: float = FIT_MAX_SCALE
) -> AiOption:
    factor = min(max(factor, lo), hi)
    items = [
        item.model_copy(update={"grams": _round_grams(item.grams * factor)})
        for item in option.items
    ]
    return option.model_copy(update={"items": items})


def _rebalanced(
    option: AiOption, target_kcal: float, target_protein: float, by_ref: dict[str, Any]
) -> AiOption | None:
    """Same calories, more protein: scale the option's protein-dense foods by ``a`` and the rest
    by ``b`` so that kcal = target and protein = target (two linear equations). None if the
    option can't be rebalanced within realistic bounds."""
    per_item = []
    for item in option.items:
        food = by_ref[item.ref]
        per_item.append(
            (float(food.kcal) * item.grams / 100, float(food.protein_g) * item.grams / 100)
        )
    total_k = sum(k for k, _ in per_item)
    total_p = sum(p for _, p in per_item)
    if total_k <= 0:
        return None
    ratio = total_p / total_k
    dense = [i for i, (k, p) in enumerate(per_item) if k > 0 and p / k > ratio]
    if not dense or len(dense) == len(per_item):
        return None
    kp = sum(per_item[i][0] for i in dense)
    pp = sum(per_item[i][1] for i in dense)
    ko, po = total_k - kp, total_p - pp
    det = kp * po - ko * pp
    if abs(det) < 1e-9:
        return None
    a = (target_kcal * po - ko * target_protein) / det
    b = (kp * target_protein - target_kcal * pp) / det
    if a > REBALANCE_MAX:  # cap the protein foods, then keep calories with the rest
        a = REBALANCE_MAX
        b = (target_kcal - a * kp) / ko if ko > 0 else b
    if not (0 < a <= REBALANCE_MAX and REBALANCE_MIN <= b <= a):
        return None
    dense_set = set(dense)
    items = [
        item.model_copy(update={"grams": _round_grams(item.grams * (a if i in dense_set else b))})
        for i, item in enumerate(option.items)
    ]
    return option.model_copy(update={"items": items})


def _fit_to(
    option: AiOption, target_kcal: float, target_protein: float, by_ref: dict[str, Any]
) -> AiOption:
    m = _macros(option, by_ref)
    if m is None or not m[0] or target_kcal <= 0:
        return option
    fitted = _scaled(option, target_kcal / m[0], ALT_FIT_MIN_SCALE, ALT_FIT_MAX_SCALE)
    fm = _macros(fitted, by_ref)
    if fm is None or target_protein < 5 or fm[1] >= target_protein * REBALANCE_BELOW:
        return fitted
    better = _rebalanced(fitted, target_kcal, target_protein * REBALANCE_AIM, by_ref)
    bm = _macros(better, by_ref) if better else None
    return better if better is not None and bm is not None and bm[1] > fm[1] else fitted


def fit_nutrition_portions(
    plan: AiNutritionPlan, by_ref: dict[str, Any], kcal_target: int
) -> AiNutritionPlan:
    planned = [_macros(m.options[0], by_ref) if m.options else None for m in plan.meals]
    day = sum(m[0] for m in planned if m)
    factor = kcal_target / day if day else 1.0
    meals = []
    for meal in plan.meals:
        if not meal.options:
            meals.append(meal)
            continue
        main = _scaled(meal.options[0], factor)
        mm = _macros(main, by_ref)
        alts = [_fit_to(o, mm[0], mm[1], by_ref) if mm else o for o in meal.options[1:]]
        meals.append(meal.model_copy(update={"options": [main, *alts]}))
    return plan.model_copy(update={"meals": meals})


def fit_alternative_portions(
    alts: AiAlternatives, by_ref: dict[str, Any], src_kcal: float, src_protein: float
) -> AiAlternatives:
    return alts.model_copy(
        update={
            "alternatives": [_fit_to(o, src_kcal, src_protein, by_ref) for o in alts.alternatives]
        }
    )


def _resolve(
    option: AiOption, by_ref: dict[str, Any], where: str, errors: list[str]
) -> list[tuple[Food, float]]:
    out = []
    for item in option.items:
        food = by_ref.get(item.ref)
        if food is None:
            errors.append(f"{where}: food ref {item.ref} is not in the catalog")
            continue
        out.append((food, float(item.grams)))
    return out


# --- workouts ------------------------------------------------------------------------------


def check_workout(
    plan: AiWorkoutPlan, req: WorkoutDraftRequest, by_ref: dict[str, Any]
) -> list[str]:
    errors: list[str] = []
    if len(plan.days) != req.days_per_week:
        errors.append(f"The plan must have exactly {req.days_per_week} days, not {len(plan.days)}")
    for d, day in enumerate(plan.days, start=1):
        where = f"Day {d} ({day.title})"
        refs = [e.ref for e in day.exercises]
        unknown = sorted({r for r in refs if r not in by_ref})
        if unknown:
            errors.append(f"{where}: exercise refs not in the catalog: {', '.join(unknown)}")
        dupes = sorted({r for r in refs if refs.count(r) > 1})
        if dupes:
            errors.append(f"{where}: exercises repeated within the day: {', '.join(dupes)}")
        if sum(e.sets for e in day.exercises) > MAX_SETS_PER_DAY:
            errors.append(f"{where}: more than {MAX_SETS_PER_DAY} sets in one session")
        if day.est_duration_min > req.session_minutes + 15:
            errors.append(
                f"{where}: {day.est_duration_min} min is longer than the "
                f"{req.session_minutes} min session"
            )
        for e in day.exercises:
            bad = [a for a in e.alternative_refs if a not in by_ref or a == e.ref]
            if bad:
                errors.append(f"{where}: invalid alternative refs for {e.ref}: {', '.join(bad)}")
    return errors


def to_workout_doc(plan: AiWorkoutPlan, by_ref: dict[str, Any]) -> WorkoutPlanDocIn:
    return WorkoutPlanDocIn.model_validate(
        {
            "weeks": 4,
            "split_name": plan.split_name or None,
            "notes": plan.notes or None,
            "days": [
                {
                    "title": day.title,
                    "notes": None,
                    "est_duration_min": max(5, day.est_duration_min),
                    "exercises": [
                        {
                            "exercise_id": by_ref[e.ref].id,
                            "sets": e.sets,
                            "reps": e.reps,
                            "load": e.load or None,
                            "rest_sec": e.rest_sec,
                            "tempo": None,
                            "superset": None,
                            "notes": e.notes or None,
                            "alternative_exercise_ids": list(
                                dict.fromkeys(by_ref[a].id for a in e.alternative_refs)
                            ),
                        }
                        for e in day.exercises
                    ],
                }
                for day in plan.days
            ],
        }
    )


# --- nutrition -----------------------------------------------------------------------------


def check_nutrition(
    plan: AiNutritionPlan,
    req: NutritionDraftRequest,
    by_ref: dict[str, Any],
    kcal_target: int,
    protein_target: int,
) -> list[str]:
    errors: list[str] = []
    if len(plan.meals) != req.meals_per_day:
        errors.append(
            f"The plan must have exactly {req.meals_per_day} meals, not {len(plan.meals)}"
        )
    day_kcal = day_protein = 0.0
    for meal in plan.meals:
        if len(meal.options) != 1 + req.alternatives_per_meal:
            errors.append(
                f"{meal.name}: give 1 planned option and {req.alternatives_per_meal} alternative(s)"
            )
        resolved = [_resolve(o, by_ref, f"{meal.name} / {o.label}", errors) for o in meal.options]
        if not resolved or not resolved[0]:
            continue
        kcal, protein = option_macros(resolved[0])
        day_kcal += kcal
        day_protein += protein
        for o, items in zip(meal.options[1:], resolved[1:], strict=True):
            a_kcal, a_protein = option_macros(items)
            if kcal and abs(a_kcal - kcal) > kcal * ALT_KCAL_TOLERANCE:
                errors.append(
                    f"{meal.name} / {o.label}: {a_kcal:.0f} kcal is not within "
                    f"{ALT_KCAL_TOLERANCE:.0%} of the planned option ({kcal:.0f} kcal)"
                )
            if protein >= 5 and a_protein < protein * ALT_MIN_PROTEIN_SHARE:
                errors.append(
                    f"{meal.name} / {o.label}: {a_protein:.0f} g protein is too far below the "
                    f"planned option ({protein:.0f} g)"
                )
    if abs(day_kcal - kcal_target) > kcal_target * DAY_KCAL_TOLERANCE:
        errors.append(
            f"The planned meals add up to {day_kcal:.0f} kcal; the target is {kcal_target} kcal "
            f"(allowed ±{DAY_KCAL_TOLERANCE:.0%})"
        )
    if day_protein < protein_target * MIN_PROTEIN_SHARE:
        errors.append(
            f"The planned meals give {day_protein:.0f} g protein; the target is {protein_target} g"
        )
    return errors


def to_nutrition_doc(
    plan: AiNutritionPlan, by_ref: dict[str, Any], kcal_target: int, protein_target: int
) -> NutritionDocIn:
    return NutritionDocIn.model_validate(
        {
            "kcal_target": kcal_target,
            "protein_target_g": protein_target,
            "notes": plan.notes or None,
            "meals": [
                {
                    "name": m.name,
                    "time_of_day": m.time_of_day,
                    "notes": None,
                    "options": [
                        {
                            "label": o.label,
                            "items": [
                                {"food_id": by_ref[i.ref].id, "grams": i.grams} for i in o.items
                            ],
                        }
                        for o in m.options
                    ],
                }
                for m in plan.meals
            ],
        }
    )


def check_alternatives(
    alts: AiAlternatives,
    count: int,
    by_ref: dict[str, Any],
    src_kcal: float,
    src_protein: float,
    src_food_ids: set[Any],
) -> list[str]:
    errors: list[str] = []
    if len(alts.alternatives) != count:
        errors.append(f"Give exactly {count} alternative(s)")
    seen: list[set[Any]] = []
    for o in alts.alternatives:
        items = _resolve(o, by_ref, o.label, errors)
        if not items:
            continue
        kcal, protein = option_macros(items)
        if abs(kcal - src_kcal) > src_kcal * ALT_KCAL_TOLERANCE:
            errors.append(
                f"{o.label}: {kcal:.0f} kcal is not within {ALT_KCAL_TOLERANCE:.0%} "
                f"of the original ({src_kcal:.0f} kcal)"
            )
        if src_protein >= 5 and protein < src_protein * ALT_MIN_PROTEIN_SHARE:
            errors.append(
                f"{o.label}: {protein:.0f} g protein vs {src_protein:.0f} g in the original"
            )
        ids = {f.id for f, _ in items}
        if ids == src_food_ids or ids in seen:
            errors.append(f"{o.label}: uses the same foods as another option")
        seen.append(ids)
    return errors
