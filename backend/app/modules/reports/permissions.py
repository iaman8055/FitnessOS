from app.security.permissions import define

REPORTS_EXPORT = define(
    "reports.export", "reports", "Download reports as CSV or PDF (member contact details included)"
)
