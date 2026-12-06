"""Deterministic stand-in for development and tests (never in production).

It builds a plausible answer from the same structured variables the prompt was rendered from,
so the whole pipeline (validation, draft creation, review UI) runs without an API key.
"""

import json
from typing import Any

from app.integrations.ai.base import LLMRequest, LLMResult


def _option(
    foods: list[dict[str, Any]], kcal: float, protein: float, offset: int
) -> list[dict[str, Any]]:
    """Two foods: a protein source sized for the protein share, a carb source for the rest."""
    by_protein = sorted(foods, key=lambda f: -(f["protein_g"] / max(f["kcal"], 1)))
    by_carbs = sorted(foods, key=lambda f: -f["carbs_g"])
    p = by_protein[offset % min(4, len(by_protein))]
    c = by_carbs[offset % min(4, len(by_carbs))]
    if c["ref"] == p["ref"] and len(by_carbs) > 1:
        c = by_carbs[(offset + 1) % min(4, len(by_carbs))]
    p_grams = min(400.0, max(30.0, protein / max(p["protein_g"], 1) * 100))
    p_kcal = p["kcal"] * p_grams / 100
    c_grams = min(600.0, max(20.0, (kcal - p_kcal) / max(c["kcal"], 1) * 100))
    return [
        {"ref": p["ref"], "grams": round(p_grams / 5) * 5},
        {"ref": c["ref"], "grams": round(c_grams / 5) * 5},
    ]


def _workout(v: dict[str, Any]) -> dict[str, Any]:
    catalog: list[dict[str, Any]] = v["catalog"]
    strength = [e for e in catalog if e["category"] == "strength"] or catalog
    core = [e for e in catalog if e["category"] == "core"]
    days = []
    for d in range(v["days_per_week"]):
        picked: list[dict[str, Any]] = []
        muscles: set[str] = set()
        for i in range(len(strength)):
            e = strength[(d * 5 + i) % len(strength)]
            if e["primary_muscle"] in muscles or e in picked:
                continue
            picked.append(e)
            muscles.add(e["primary_muscle"])
            if len(picked) == 5:
                break
        if core:
            picked.append(core[d % len(core)])
        exercises = []
        for e in picked:
            alt = next(
                (
                    a
                    for a in catalog
                    if a["primary_muscle"] == e["primary_muscle"] and a["ref"] != e["ref"]
                ),
                None,
            )
            exercises.append(
                {
                    "ref": e["ref"],
                    "sets": 3,
                    "reps": "30s" if e["category"] == "core" else "8-12",
                    "rest_sec": 60 if e["category"] == "core" else 90,
                    "load": "RPE 7",
                    "notes": "",
                    "alternative_refs": [alt["ref"]] if alt else [],
                }
            )
        days.append(
            {
                "title": f"Day {d + 1}",
                "est_duration_min": min(v["session_minutes"], 60),
                "exercises": exercises,
            }
        )
    return {"split_name": "Full body", "notes": "Warm up for 5-10 minutes first.", "days": days}


def _nutrition(v: dict[str, Any]) -> dict[str, Any]:
    foods: list[dict[str, Any]] = v["catalog"]
    n = v["meals_per_day"]
    shares = [0.25, 0.1, 0.3, 0.1, 0.25, 0.1][:n]
    total = sum(shares)
    names = ["Breakfast", "Mid-morning", "Lunch", "Evening snack", "Dinner", "Late snack"]
    times = ["08:00", "11:00", "13:30", "17:00", "20:30", "22:00"]
    meals = []
    for i, share in enumerate(shares):
        kcal = v["kcal_target"] * share / total
        protein = v["protein_target_g"] * share / total
        options = [
            {"label": "Planned", "items": _option(foods, kcal, protein, i + o * 3)}
            for o in range(1 + v["alternatives_per_meal"])
        ]
        for o, opt in enumerate(options[1:], start=1):
            opt["label"] = f"Alternative {o}"
        meals.append({"name": names[i], "time_of_day": times[i], "options": options})
    return {"notes": "Drink 2-3 litres of water a day.", "meals": meals}


def _alternatives(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "alternatives": [
            {
                "label": f"Swap {i + 1}",
                "items": _option(v["catalog"], v["kcal"], v["protein_g"], i + 1),
            }
            for i in range(v["count"])
        ]
    }


class FakeProvider:
    name = "fake"

    async def generate_structured(self, request: LLMRequest) -> LLMResult:
        build = {"workout": _workout, "nutrition": _nutrition, "alternatives": _alternatives}[
            request.task
        ]
        return LLMResult(
            text=json.dumps(build(request.variables)),
            model="fake-1",
            tokens_in=len(request.prompt) // 4,
            tokens_out=None,
        )
