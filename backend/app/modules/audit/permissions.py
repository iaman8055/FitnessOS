from app.security.permissions import define

AUDIT_READ = define("audit.read", "audit", "View the gym's security and activity audit log")
