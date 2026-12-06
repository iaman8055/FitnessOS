"""Permission keys (declared in code by each module) and system role templates (ADR-006).

Modules declare keys in their ``permissions.py`` with ``define()``. ``catalog()`` imports every
module's declarations so the registry is complete no matter which module was imported first.
Which *custom* roles hold which keys is data (``role_permissions``, Phase 5).
"""

import importlib
from dataclasses import dataclass
from enum import StrEnum

# Modules that declare permissions. Add a module here when it gets a permissions.py.
PERMISSION_MODULES: tuple[str, ...] = (
    "app.modules.staff.permissions",
    "app.modules.invitations.permissions",
    "app.modules.audit.permissions",
    "app.modules.gyms.permissions",
    "app.modules.branches.permissions",
    "app.modules.subscriptions.permissions",
    "app.modules.members.permissions",
    "app.modules.memberships.permissions",
    "app.modules.payments.permissions",
    "app.modules.trainers.permissions",
    "app.modules.workouts.permissions",
    "app.modules.nutrition.permissions",
    "app.modules.ai_plans.permissions",
    "app.modules.attendance.permissions",
    "app.modules.community.permissions",
    "app.modules.leads.permissions",
    "app.modules.whatsapp.permissions",
    "app.modules.notifications.permissions",
    "app.modules.reports.permissions",
)


@dataclass(frozen=True, slots=True)
class Permission:
    key: str
    module: str
    description: str


_REGISTRY: dict[str, Permission] = {}


def define(key: str, module: str, description: str) -> str:
    """Register a permission key; returns the key so modules can bind constants to it."""
    existing = _REGISTRY.get(key)
    if existing and existing != Permission(key, module, description):
        raise ValueError(f"permission {key!r} declared twice with different metadata")
    if not key.startswith(f"{module}.") or key.count(".") < 1:
        raise ValueError(f"permission {key!r} must be namespaced as '{module}.<action>'")
    _REGISTRY[key] = Permission(key, module, description)
    return key


def catalog() -> dict[str, Permission]:
    for mod in PERMISSION_MODULES:
        importlib.import_module(mod)
    return dict(_REGISTRY)


class RoleTemplate(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    FRONT_DESK = "front_desk"
    TRAINER = "trainer"
    MEMBER = "member"


@dataclass(frozen=True, slots=True)
class TemplateSpec:
    name: str
    description: str
    # None = every key in the catalog (owner).
    keys: frozenset[str] | None


# Keys referenced here must exist in the catalog (unit-tested). Later phases extend each set
# when their module declares new keys.
TEMPLATES: dict[RoleTemplate, TemplateSpec] = {
    RoleTemplate.OWNER: TemplateSpec("Owner", "Full access to the gym.", None),
    RoleTemplate.MANAGER: TemplateSpec(
        "Manager",
        "Runs day-to-day operations and staff, without billing or role administration.",
        frozenset(
            {
                "dashboard.read",
                "staff.read",
                "staff.invite",
                "staff.manage",
                "roles.read",
                "branches.read",
                "branches.manage",
                "members.read",
                "members.create",
                "members.update",
                "members.delete",
                "members.invite",
                "memberships.read",
                "memberships.sell",
                "memberships.manage",
                "memberships.plans",
                "payments.read",
                "payments.record",
                "payments.void",
                "reports.read",
                "reports.export",
                "trainers.read",
                "trainers.manage",
                "workouts.read",
                "workouts.manage",
                "workouts.publish",
                "workouts.assign",
                "workouts.assign_bulk",
                "nutrition.read",
                "nutrition.manage",
                "nutrition.publish",
                "nutrition.assign",
                "progress.read",
                "progress.record",
                "ai.generate",
                "attendance.read",
                "attendance.record",
                "devices.manage",
                "community.read",
                "community.post",
                "community.manage",
                "leads.read",
                "leads.manage",
                "leads.convert",
                "whatsapp.send",
                "notifications.manage",
            }
        ),
    ),
    RoleTemplate.FRONT_DESK: TemplateSpec(
        "Front desk",
        "Member check-in, registration and payments at reception.",
        frozenset(
            {
                "dashboard.read",
                "branches.read",
                "members.read",
                "members.create",
                "members.update",
                "members.invite",
                "memberships.read",
                "memberships.sell",
                "memberships.manage",
                "payments.read",
                "payments.record",
                "trainers.read",
                "progress.read",
                "progress.record",
                "attendance.read",
                "attendance.record",
                "community.read",
                "leads.read",
                "leads.manage",
                "leads.convert",
                "whatsapp.send",
            }
        ),
    ),
    RoleTemplate.TRAINER: TemplateSpec(
        "Trainer",
        "Coaches assigned members: workouts, nutrition and progress.",
        frozenset(
            {
                "branches.read",
                "members.read_assigned",
                "trainers.workspace",
                "trainers.read",
                "workouts.read",
                "workouts.manage",
                "workouts.publish",
                "workouts.assign",
                "nutrition.read",
                "nutrition.manage",
                "nutrition.publish",
                "nutrition.assign",
                "progress.read",
                "progress.record",
                "ai.generate",
                "community.read",
                "community.post",
            }
        ),
    ),
    RoleTemplate.MEMBER: TemplateSpec(
        "Member", "Self-service member app access only.", frozenset()
    ),
}


def template_permissions(template: str) -> frozenset[str]:
    spec = TEMPLATES.get(RoleTemplate(template))
    if spec is None:
        return frozenset()
    return frozenset(catalog()) if spec.keys is None else spec.keys
