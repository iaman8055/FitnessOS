from app.security.permissions import define

BRANCHES_READ = define("branches.read", "branches", "View the gym's branches")
BRANCHES_MANAGE = define("branches.manage", "branches", "Create and edit branches")
