"""Global exercise library seeded by migration 0008 (gym_id NULL rows, read-only to gyms).

IDs are UUIDv5 of the name so re-seeding is idempotent and plans keep stable references.
Tuple: (name, category, primary muscle, secondary muscles, equipment, difficulty, unilateral)
"""

import uuid

_NS = uuid.UUID("6f1c3d8e-2b1a-4c5e-9f7a-0e9d8c7b6a50")


def exercise_id(name: str) -> uuid.UUID:
    return uuid.uuid5(_NS, name.lower())


S, C, M, CO, P = "strength", "cardio", "mobility", "core", "plyometric"
B, IM, A = "beginner", "intermediate", "advanced"

GLOBAL_EXERCISES: list[tuple[str, str, str, list[str], list[str], str, bool]] = [
    # Chest
    (
        "Barbell Bench Press",
        S,
        "chest",
        ["triceps", "front delts"],
        ["barbell", "bench"],
        IM,
        False,
    ),
    (
        "Incline Dumbbell Press",
        S,
        "chest",
        ["front delts", "triceps"],
        ["dumbbells", "bench"],
        B,
        False,
    ),
    (
        "Dumbbell Bench Press",
        S,
        "chest",
        ["triceps", "front delts"],
        ["dumbbells", "bench"],
        B,
        False,
    ),
    ("Push-up", S, "chest", ["triceps", "core"], ["bodyweight"], B, False),
    ("Cable Fly", S, "chest", ["front delts"], ["cable"], B, False),
    ("Machine Chest Press", S, "chest", ["triceps"], ["machine"], B, False),
    ("Chest Dip", S, "chest", ["triceps"], ["dip station"], IM, False),
    # Back
    ("Deadlift", S, "back", ["glutes", "hamstrings", "forearms"], ["barbell"], A, False),
    ("Pull-up", S, "back", ["biceps"], ["pull-up bar"], IM, False),
    ("Lat Pulldown", S, "back", ["biceps"], ["cable"], B, False),
    ("Barbell Row", S, "back", ["biceps", "rear delts"], ["barbell"], IM, False),
    ("One-arm Dumbbell Row", S, "back", ["biceps"], ["dumbbells", "bench"], B, True),
    ("Seated Cable Row", S, "back", ["biceps", "rear delts"], ["cable"], B, False),
    ("Chest-supported Row", S, "back", ["rear delts"], ["dumbbells", "bench"], B, False),
    ("Face Pull", S, "rear delts", ["upper back"], ["cable"], B, False),
    # Shoulders
    ("Overhead Press", S, "shoulders", ["triceps", "core"], ["barbell"], IM, False),
    (
        "Seated Dumbbell Shoulder Press",
        S,
        "shoulders",
        ["triceps"],
        ["dumbbells", "bench"],
        B,
        False,
    ),
    ("Lateral Raise", S, "shoulders", [], ["dumbbells"], B, False),
    ("Rear Delt Fly", S, "rear delts", ["upper back"], ["dumbbells"], B, False),
    ("Arnold Press", S, "shoulders", ["triceps"], ["dumbbells"], IM, False),
    # Arms
    ("Barbell Curl", S, "biceps", ["forearms"], ["barbell"], B, False),
    ("Dumbbell Curl", S, "biceps", ["forearms"], ["dumbbells"], B, False),
    ("Hammer Curl", S, "biceps", ["forearms"], ["dumbbells"], B, False),
    ("Cable Triceps Pushdown", S, "triceps", [], ["cable"], B, False),
    ("Overhead Triceps Extension", S, "triceps", [], ["dumbbells"], B, False),
    ("Close-grip Bench Press", S, "triceps", ["chest"], ["barbell", "bench"], IM, False),
    ("Skull Crusher", S, "triceps", [], ["ez bar", "bench"], IM, False),
    # Legs
    ("Back Squat", S, "quads", ["glutes", "core"], ["barbell", "rack"], IM, False),
    ("Front Squat", S, "quads", ["glutes", "core"], ["barbell", "rack"], A, False),
    ("Goblet Squat", S, "quads", ["glutes"], ["dumbbells"], B, False),
    ("Leg Press", S, "quads", ["glutes"], ["machine"], B, False),
    ("Bulgarian Split Squat", S, "quads", ["glutes"], ["dumbbells", "bench"], IM, True),
    ("Walking Lunge", S, "quads", ["glutes"], ["dumbbells"], B, True),
    ("Leg Extension", S, "quads", [], ["machine"], B, False),
    ("Romanian Deadlift", S, "hamstrings", ["glutes", "lower back"], ["barbell"], IM, False),
    ("Lying Leg Curl", S, "hamstrings", [], ["machine"], B, False),
    ("Hip Thrust", S, "glutes", ["hamstrings"], ["barbell", "bench"], B, False),
    ("Glute Bridge", S, "glutes", ["hamstrings"], ["bodyweight"], B, False),
    ("Standing Calf Raise", S, "calves", [], ["machine"], B, False),
    ("Seated Calf Raise", S, "calves", [], ["machine"], B, False),
    ("Step-up", S, "quads", ["glutes"], ["dumbbells", "box"], B, True),
    # Core
    ("Plank", CO, "core", ["shoulders"], ["bodyweight"], B, False),
    ("Side Plank", CO, "core", ["obliques"], ["bodyweight"], B, True),
    ("Hanging Knee Raise", CO, "core", ["hip flexors"], ["pull-up bar"], IM, False),
    ("Cable Crunch", CO, "core", [], ["cable"], B, False),
    ("Dead Bug", CO, "core", [], ["bodyweight"], B, False),
    ("Russian Twist", CO, "obliques", ["core"], ["bodyweight"], B, False),
    ("Ab Wheel Rollout", CO, "core", ["lats"], ["ab wheel"], A, False),
    # Cardio & conditioning
    ("Treadmill Walk", C, "cardio", [], ["treadmill"], B, False),
    ("Treadmill Run", C, "cardio", [], ["treadmill"], IM, False),
    ("Stationary Bike", C, "cardio", ["quads"], ["bike"], B, False),
    ("Rowing Machine", C, "cardio", ["back", "legs"], ["rower"], B, False),
    ("Elliptical", C, "cardio", [], ["elliptical"], B, False),
    ("Stair Climber", C, "cardio", ["glutes"], ["stair climber"], IM, False),
    ("Jump Rope", C, "cardio", ["calves"], ["jump rope"], B, False),
    ("Burpee", P, "full body", ["chest", "quads"], ["bodyweight"], IM, False),
    ("Kettlebell Swing", P, "glutes", ["hamstrings", "core"], ["kettlebell"], IM, False),
    ("Box Jump", P, "quads", ["glutes", "calves"], ["box"], IM, False),
    ("Mountain Climber", C, "core", ["shoulders"], ["bodyweight"], B, False),
    # Mobility
    ("Cat-Cow", M, "spine", [], ["bodyweight"], B, False),
    ("World's Greatest Stretch", M, "hips", ["thoracic spine"], ["bodyweight"], B, True),
    ("Hip Flexor Stretch", M, "hip flexors", [], ["bodyweight"], B, True),
    ("Foam Roll Quads", M, "quads", [], ["foam roller"], B, False),
    ("Band Pull-apart", M, "rear delts", ["upper back"], ["resistance band"], B, False),
]
