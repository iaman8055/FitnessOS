from app.security.permissions import define

NOTIFICATIONS_MANAGE = define(
    "notifications.manage",
    "notifications",
    "Edit the gym's notification messages and view or retry the delivery log",
)
