from app.security.permissions import define

ATTENDANCE_READ = define("attendance.read", "attendance", "View check-ins and attendance history")
ATTENDANCE_RECORD = define(
    "attendance.record",
    "attendance",
    "Check members in manually, void check-ins and resolve unknown device users",
)
DEVICES_MANAGE = define(
    "devices.manage",
    "devices",
    "Register biometric devices and agents, rotate credentials, manage device enrolments",
)
