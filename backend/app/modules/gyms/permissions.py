from app.security.permissions import define

GYM_MANAGE = define("gym.manage", "gym", "Update the gym's profile, logo and settings")
DASHBOARD_READ = define("dashboard.read", "dashboard", "View the gym dashboard")
