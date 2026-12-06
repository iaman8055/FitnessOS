from app.security.permissions import define

WORKOUTS_READ = define("workouts.read", "workouts", "View the exercise library and workout plans")
WORKOUTS_MANAGE = define(
    "workouts.manage", "workouts", "Create and edit workout plans and custom exercises"
)
WORKOUTS_PUBLISH = define("workouts.publish", "workouts", "Publish workout plan versions")
WORKOUTS_ASSIGN = define("workouts.assign", "workouts", "Assign workout plans to members")
WORKOUTS_ASSIGN_BULK = define(
    "workouts.assign_bulk", "workouts", "Assign a workout plan to many members at once"
)
