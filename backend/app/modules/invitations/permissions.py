from app.security.permissions import define

STAFF_INVITE = define(
    "staff.invite", "staff", "Invite people to the gym and revoke pending invitations"
)
