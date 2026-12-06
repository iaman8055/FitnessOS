from app.security.permissions import define

LEADS_READ = define("leads.read", "leads", "View enquiries, the pipeline and follow-ups")
LEADS_MANAGE = define(
    "leads.manage", "leads", "Add and update enquiries, schedule and complete follow-ups"
)
LEADS_CONVERT = define(
    "leads.convert",
    "leads",
    "Convert an enquiry into a member (needs the member, membership and payment permissions "
    "for the parts used)",
)
