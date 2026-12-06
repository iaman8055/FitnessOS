from app.security.permissions import define

NUTRITION_READ = define("nutrition.read", "nutrition", "View foods, nutrition plans and targets")
NUTRITION_MANAGE = define(
    "nutrition.manage", "nutrition", "Create and edit nutrition plans, custom foods and targets"
)
NUTRITION_PUBLISH = define("nutrition.publish", "nutrition", "Publish nutrition plan versions")
NUTRITION_ASSIGN = define("nutrition.assign", "nutrition", "Assign nutrition plans to members")
PROGRESS_READ = define("progress.read", "progress", "View fitness profiles and body metrics")
PROGRESS_RECORD = define(
    "progress.record", "progress", "Record body metrics and edit fitness profiles"
)
