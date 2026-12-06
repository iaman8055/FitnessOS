from app.security.permissions import define

BILLING_READ = define(
    "billing.read", "billing", "View the gym's FitnessOS plan, usage and invoices"
)
