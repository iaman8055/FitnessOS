from app.security.permissions import define

STAFF_READ = define("staff.read", "staff", "View the gym's staff, trainers and their roles")
STAFF_MANAGE = define(
    "staff.manage", "staff", "Change staff roles and branch access; disable or re-enable staff"
)
ROLES_READ = define("roles.read", "roles", "View roles and the permission catalog")
ROLES_MANAGE = define("roles.manage", "roles", "Create, edit and delete custom roles")
