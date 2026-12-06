from app.security.permissions import define

MEMBERS_READ = define("members.read", "members", "View members and their membership history")
MEMBERS_READ_ASSIGNED = define(
    "members.read_assigned",
    "members",
    "View only members assigned to you (no payments or balances)",
)
MEMBERS_CREATE = define("members.create", "members", "Register new members")
MEMBERS_UPDATE = define("members.update", "members", "Edit member details and add notes")
MEMBERS_DELETE = define("members.delete", "members", "Delete (archive) members")
MEMBERS_INVITE = define("members.invite", "members", "Invite members to the member app")
