from app.security.permissions import define

TRAINERS_READ = define("trainers.read", "trainers", "View trainers, their profiles and clients")
TRAINERS_MANAGE = define(
    "trainers.manage",
    "trainers",
    "Edit trainer profiles, assign members and schedule PT for anyone",
)
TRAINERS_WORKSPACE = define(
    "trainers.workspace",
    "trainers",
    "Trainer workspace: own profile, own PT schedule, notes on assigned members",
)
