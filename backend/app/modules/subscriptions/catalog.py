"""Feature catalog (ADR-006). Keys are referenced by code (``require_feature``, ``enforce_limit``),
so they live here; which plan grants what is data the platform admin edits."""

from dataclasses import dataclass
from enum import StrEnum

from app.modules.subscriptions.models import FeatureKind


class F(StrEnum):
    # Boolean features (module gates)
    AUDIT_LOG = "audit_log"
    CUSTOM_ROLES = "custom_roles"
    WORKOUTS = "workouts"
    NUTRITION = "nutrition"
    AI_PLANS = "ai_plans"
    BIOMETRIC_ATTENDANCE = "biometric_attendance"
    COMMUNITY = "community"
    WHATSAPP = "whatsapp"
    ADVANCED_REPORTS = "advanced_reports"
    # Usage limits
    MEMBERS_MAX = "members.max"
    STAFF_MAX = "staff.max"
    BRANCHES_MAX = "branches.max"
    AI_GENERATIONS_MONTHLY = "ai_generations.monthly"


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    key: F
    name: str
    description: str
    kind: FeatureKind
    unit: str | None = None


CATALOG: tuple[FeatureSpec, ...] = (
    FeatureSpec(
        F.MEMBERS_MAX,
        "Members",
        "Active members (with or without app access)",
        FeatureKind.LIMIT,
        "members",
    ),
    FeatureSpec(
        F.STAFF_MAX,
        "Staff & trainers",
        "Owners, staff and trainers, including pending invitations",
        FeatureKind.LIMIT,
        "people",
    ),
    FeatureSpec(F.BRANCHES_MAX, "Branches", "Active branches", FeatureKind.LIMIT, "branches"),
    FeatureSpec(
        F.AI_GENERATIONS_MONTHLY,
        "AI plan drafts",
        "AI workout/nutrition drafts per calendar month",
        FeatureKind.LIMIT,
        "per month",
    ),
    FeatureSpec(
        F.AUDIT_LOG,
        "Activity log",
        "Security and activity audit log for the gym",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.CUSTOM_ROLES,
        "Custom staff roles",
        "Create roles beyond the built-in templates",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.WORKOUTS,
        "Workout plans",
        "Exercise library, plan builder and member workout tracking",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.NUTRITION, "Nutrition", "Nutrition plans, targets and meal tracking", FeatureKind.BOOLEAN
    ),
    FeatureSpec(
        F.AI_PLANS,
        "AI personalisation",
        "AI-assisted workout and nutrition drafts",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.BIOMETRIC_ATTENDANCE,
        "Biometric attendance",
        "Device integration and attendance analytics",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.COMMUNITY,
        "Community",
        "Feed, notices, events, competitions and Wall of Fame",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.WHATSAPP,
        "WhatsApp",
        "WhatsApp Business messaging for leads and reminders",
        FeatureKind.BOOLEAN,
    ),
    FeatureSpec(
        F.ADVANCED_REPORTS,
        "Advanced reports",
        "Full report catalog with exports",
        FeatureKind.BOOLEAN,
    ),
)

BY_KEY: dict[str, FeatureSpec] = {f.key.value: f for f in CATALOG}
