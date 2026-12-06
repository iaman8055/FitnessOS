from app.security.permissions import define

PAYMENTS_READ = define("payments.read", "payments", "View payments and receipts")
PAYMENTS_RECORD = define("payments.record", "payments", "Record member payments")
PAYMENTS_VOID = define("payments.void", "payments", "Void recorded payments")
REPORTS_READ = define("reports.read", "reports", "View membership and revenue reports")
