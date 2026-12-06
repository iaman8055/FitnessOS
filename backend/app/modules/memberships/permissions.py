from app.security.permissions import define

MEMBERSHIPS_READ = define("memberships.read", "memberships", "View membership plans and terms")
MEMBERSHIPS_SELL = define("memberships.sell", "memberships", "Sell and renew memberships")
MEMBERSHIPS_MANAGE = define(
    "memberships.manage", "memberships", "Freeze, unfreeze and cancel memberships; reminder rules"
)
MEMBERSHIPS_PLANS = define(
    "memberships.plans", "memberships", "Create and edit membership plans and prices"
)
