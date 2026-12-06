"""Development-only demo data: one platform admin, two gyms and a user for every role.

Refuses to run in production/staging. Idempotent: existing demo users/gyms are left alone.
Password for every demo account: FOS_DEMO_PASSWORD (default below, dev only).
Usage: python -m app.scripts.seed_demo

Accounts (email):
  admin@fitnessos.demo               platform admin
  owner@irontemple.demo              owner, Iron Temple
  manager@irontemple.demo            staff (Manager), Iron Temple
  frontdesk@irontemple.demo          staff (Front desk), Iron Temple
  coach@fitnessos.demo               trainer at BOTH gyms (exercises the gym picker)
  member@irontemple.demo             member, Iron Temple
  owner@pulsefitness.demo            owner, Pulse Fitness
"""

import asyncio
import os
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.resources import Resources
from app.database.session import Database
from app.modules.auth.models import User
from app.modules.subscriptions.catalog import BY_KEY, F
from app.modules.subscriptions.models import (
    FeatureKind,
    GymSubscription,
    SaasPlan,
    SaasPlanFeature,
    SaasPlanPrice,
)
from app.modules.subscriptions.service import SubscriptionService
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Gym, GymUser
from app.scripts.sync_catalog import sync, sync_features
from app.security.context import RequestContext
from app.security.passwords import hash_password

DEFAULT_PASSWORD = "Demo-Workout-2026"  # noqa: S105  (dev-only seed, refused in production)

GYMS = [("Iron Temple", "iron-temple"), ("Pulse Fitness", "pulse-fitness")]
USERS = [
    ("admin@fitnessos.demo", "Asha Admin", True),
    ("owner@irontemple.demo", "Rohan Mehta", False),
    ("manager@irontemple.demo", "Neha Kapoor", False),
    ("frontdesk@irontemple.demo", "Imran Shaikh", False),
    ("coach@fitnessos.demo", "Vikram Rao", False),
    ("member@irontemple.demo", "Priya Nair", False),
    ("owner@pulsefitness.demo", "Kavya Iyer", False),
]
# (email, gym slug, kind, role template)
MEMBERSHIPS = [
    ("owner@irontemple.demo", "iron-temple", "owner", "owner"),
    ("manager@irontemple.demo", "iron-temple", "staff", "manager"),
    ("frontdesk@irontemple.demo", "iron-temple", "staff", "front_desk"),
    ("coach@fitnessos.demo", "iron-temple", "trainer", "trainer"),
    ("coach@fitnessos.demo", "pulse-fitness", "trainer", "trainer"),
    ("member@irontemple.demo", "iron-temple", "member", "member"),
    ("owner@pulsefitness.demo", "pulse-fitness", "owner", "owner"),
]


# (code, name, trial days, monthly price in paise, yearly price, {feature: limit|True})
PLANS: list[tuple[str, str, int, int, int, dict[F, int | bool | None]]] = [
    (
        "starter",
        "Starter",
        14,
        149900,
        1499000,
        {F.MEMBERS_MAX: 150, F.STAFF_MAX: 5, F.BRANCHES_MAX: 1, F.WORKOUTS: True},
    ),
    (
        "growth",
        "Growth",
        14,
        349900,
        3499000,
        {
            F.MEMBERS_MAX: 500,
            F.STAFF_MAX: 15,
            F.BRANCHES_MAX: 3,
            F.AUDIT_LOG: True,
            F.WORKOUTS: True,
            F.NUTRITION: True,
            F.COMMUNITY: True,
            F.BIOMETRIC_ATTENDANCE: True,
            # Demo only: lets the seeded gym try AI drafts with the fake provider.
            F.AI_PLANS: True,
            F.AI_GENERATIONS_MONTHLY: 30,
        },
    ),
    (
        "pro",
        "Pro",
        14,
        699900,
        6999000,
        {
            **{F(k): True for k, spec in BY_KEY.items() if spec.kind == FeatureKind.BOOLEAN},
            F.MEMBERS_MAX: None,
            F.STAFF_MAX: 50,
            F.BRANCHES_MAX: 10,
            F.AI_GENERATIONS_MONTHLY: 200,
        },
    ),
]
# gym slug → (plan code, start_trial)
SUBSCRIPTIONS = {"iron-temple": ("growth", False), "pulse-fitness": ("starter", True)}


async def seed_plans(db: Database) -> dict[str, SaasPlan]:
    plans: dict[str, SaasPlan] = {}
    async with db.global_transaction() as s:
        for order, (code, name, trial, monthly, yearly, grants) in enumerate(PLANS):
            plan = await s.scalar(select(SaasPlan).where(SaasPlan.code == code))
            if plan is None:
                plan = SaasPlan(
                    code=code, name=name, trial_days=trial, status="active", sort_order=order
                )
                s.add(plan)
                await s.flush()
                for key, spec in BY_KEY.items():
                    grant = grants.get(F(key), False)
                    if spec.kind == FeatureKind.LIMIT:
                        enabled = key in {g.value for g in grants}
                        limit = (
                            grant
                            if enabled and not isinstance(grant, bool)
                            else (None if enabled else 0)
                        )
                        s.add(
                            SaasPlanFeature(
                                plan_id=plan.id, feature_key=key, enabled=enabled, limit_value=limit
                            )
                        )
                    else:
                        s.add(
                            SaasPlanFeature(plan_id=plan.id, feature_key=key, enabled=bool(grant))
                        )
                for interval, amount in (("month", monthly), ("year", yearly)):
                    s.add(
                        SaasPlanPrice(
                            plan_id=plan.id,
                            billing_interval=interval,
                            amount_minor=amount,
                            currency="INR",
                        )
                    )
            plans[code] = plan
    return plans


async def seed(res: Resources, password: str) -> None:
    db = res.db
    await sync(db)
    await sync_features(db)
    plans = await seed_plans(db)
    pw_hash = await hash_password(password)

    gyms: dict[str, Gym] = {}
    for name, slug in GYMS:
        async with db.global_transaction() as s:
            gym = await s.scalar(select(Gym).where(Gym.slug == slug))
        gyms[slug] = gym or await tenants.create_gym(db, name=name, slug=slug)

    users: dict[str, User] = {}
    async with db.global_transaction() as s:
        for email, full_name, admin in USERS:
            user = await s.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(
                    email=email, full_name=full_name, password_hash=pw_hash, is_platform_admin=admin
                )
                s.add(user)
                await s.flush()
            else:
                user.password_hash = pw_hash  # keep demo logins in step with FOS_DEMO_PASSWORD
            users[email] = user

    for email, slug, kind, template in MEMBERSHIPS:
        gym = gyms[slug]
        async with db.tenant_transaction(gym.id) as s:
            exists = await s.scalar(
                select(GymUser.id).where(
                    GymUser.gym_id == gym.id, GymUser.user_id == users[email].id
                )
            )
            if exists:
                continue
            role = await tenants.system_role(s, gym.id, template)
            assert role is not None
            await tenants.add_gym_user(
                s, gym_id=gym.id, user_id=users[email].id, kind=kind, role_id=role.id
            )

    for slug, (code, trial) in SUBSCRIPTIONS.items():
        gym = gyms[slug]
        async with db.global_transaction() as s:
            if await s.scalar(select(GymSubscription.id).where(GymSubscription.gym_id == gym.id)):
                continue
            price_id = await s.scalar(
                select(SaasPlanPrice.id).where(
                    SaasPlanPrice.plan_id == plans[code].id,
                    SaasPlanPrice.billing_interval == "month",
                    SaasPlanPrice.active.is_(True),
                )
            )
        await SubscriptionService(res).assign_plan(
            actor=None, gym_id=gym.id, plan_id=plans[code].id, price_id=price_id, start_trial=trial
        )

    await seed_members(
        res, gyms["iron-temple"], users["owner@irontemple.demo"], users["member@irontemple.demo"]
    )


MEMBERSHIP_PLANS = [
    # name, months, price, registration fee, freeze days, freeze times, grace days
    ("Monthly", 1, 150000, 50000, 7, 1, 5),
    ("Quarterly", 3, 400000, 50000, 15, 2, 7),
    ("Annual", 12, 1400000, 0, 30, 3, 10),
]
DEMO_MEMBERS = [
    # first, last, phone, plan index, days ago started, paid fraction
    ("Aditi", "Sharma", "9820011001", 0, 3, 1.0),
    ("Karan", "Malhotra", "9820011002", 1, 40, 1.0),
    ("Sneha", "Pillai", "9820011003", 2, 120, 0.5),
    ("Rahul", "Verma", "9820011004", 0, 27, 1.0),
    ("Meera", "Joshi", "9820011005", 0, 36, 1.0),
    ("Arjun", "Reddy", "9820011006", 1, 85, 0.0),
    ("Fatima", "Khan", "9820011007", 0, 10, 0.6),
]


async def seed_members(res: Resources, gym: Gym, owner: User, member_user: User) -> None:
    from datetime import timedelta

    from app.core.dates import local_today
    from app.core.ids import new_id
    from app.modules.auth.models import TokenScope
    from app.modules.members.models import Member
    from app.modules.members.service import MemberService
    from app.modules.memberships.models import MembershipPlan, MemberSubscription
    from app.modules.memberships.service import MembershipService
    from app.modules.payments.service import PaymentService
    from app.security.context import RequestContext
    from app.security.permissions import template_permissions

    async with res.db.tenant_transaction(gym.id) as s:
        owner_gu = await s.scalar(
            select(GymUser).where(GymUser.gym_id == gym.id, GymUser.user_id == owner.id)
        )
        member_gu = await s.scalar(
            select(GymUser).where(GymUser.gym_id == gym.id, GymUser.user_id == member_user.id)
        )
        assert owner_gu is not None
        # Resumable: reuse plans from an earlier (possibly interrupted) run.
        plan_ids = list(
            (
                await s.scalars(
                    select(MembershipPlan.id)
                    .where(MembershipPlan.gym_id == gym.id)
                    .order_by(MembershipPlan.sort_order)
                )
            ).all()
        )
        plans_to_create = [] if plan_ids else MEMBERSHIP_PLANS
        for order, (name, months, price, fee, fdays, ftimes, grace) in enumerate(plans_to_create):
            plan = MembershipPlan(
                gym_id=gym.id,
                name=name,
                duration_value=months,
                duration_unit="month",
                price_minor=price,
                registration_fee_minor=fee,
                currency="INR",
                freeze_max_days=fdays,
                freeze_max_times=ftimes,
                grace_days=grace,
                status="active",
                sort_order=order,
            )
            s.add(plan)
            await s.flush()
            plan_ids.append(plan.id)
    ctx = RequestContext(
        user_id=owner.id,
        session_id=new_id(),
        scope=TokenScope.TENANT,
        is_platform_admin=False,
        gym_id=gym.id,
        gym_user_id=owner_gu.id,
        kind="owner",
        permissions=template_permissions("owner"),
    )
    today = local_today(gym.timezone)
    members = MemberService(res)
    sales = MembershipService(res)
    payments = PaymentService(res)
    rows = [*DEMO_MEMBERS, ("Priya", "Nair", None, 1, 15, 1.0)]
    seeded_any = False
    for first, last, phone, plan_index, days_ago, fraction in rows:
        async with res.db.tenant_transaction(gym.id) as s:
            existing = await s.scalar(
                select(Member).where(
                    Member.gym_id == gym.id, Member.first_name == first, Member.last_name == last
                )
            )
            has_sub = existing is not None and bool(
                await s.scalar(
                    select(MemberSubscription.id).where(MemberSubscription.member_id == existing.id)
                )
            )
        if has_sub:
            continue  # seeded by an earlier run
        seeded_any = True
        member = existing or await members.create(
            ctx,
            {
                "first_name": first,
                "last_name": last,
                "phone": f"+91{phone}" if phone else None,
                "joined_on": today - timedelta(days=days_ago),
            },
            allow_duplicate_phone=True,
        )
        if first == "Priya" and member_gu is not None:  # the demo member account
            async with res.db.tenant_transaction(gym.id) as s:
                (await s.get_one(Member, member.id)).gym_user_id = member_gu.id
        sub = await sales.sell(
            ctx,
            member.id,
            plan_id=plan_ids[plan_index],
            # Sales may be backdated at most 31 days; older "joined" members start at the limit.
            start_date=today - timedelta(days=min(days_ago, 31)),
            discount_minor=0,
            discount_reason=None,
        )
        amount = int(sub.amount_due_minor * fraction)
        if amount > 0:
            await payments.record(
                ctx,
                member_id=member.id,
                amount_minor=amount,
                method="upi" if fraction == 1.0 else "cash",
                paid_at=None,
                reference=None,
                notes=None,
                allocations=None,
                idempotency_key=f"seed-{member.id}",
            )
    if not seeded_any:
        return  # members, coaching and workouts were all seeded by an earlier run
    await seed_trainer_work(res, ctx, gym)
    await seed_workouts(res, ctx)

    from app.modules.memberships.daily import DailySummary, run_gym

    await run_gym(res, gym.id, gym.timezone, DailySummary())


def main() -> int:
    settings = get_settings()
    if settings.environment not in ("development", "test"):
        print("seed_demo: refusing to run outside development/test", file=sys.stderr)
        return 1
    from dotenv import dotenv_values

    password = (
        os.environ.get("FOS_DEMO_PASSWORD")
        or dotenv_values(".env").get("FOS_DEMO_PASSWORD")
        or DEFAULT_PASSWORD
    )

    async def _run() -> None:
        res = Resources.create(settings)
        try:
            await seed(res, password)
        finally:
            await res.close()

    asyncio.run(_run())
    print(
        "seed_demo: done. Accounts are listed in app/scripts/seed_demo.py; "
        "password from FOS_DEMO_PASSWORD (or the dev default)."
    )
    return 0


async def seed_trainer_work(res: Resources, ctx: object, gym: Gym) -> None:
    """Demo coach gets four clients and two PT sessions (dev seed only)."""
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo

    from app.core.dates import local_today
    from app.modules.members.models import Member
    from app.modules.trainers.service import TrainerService

    async with res.db.tenant_transaction(gym.id) as s:
        coach_gu = await s.scalar(
            select(GymUser.id)
            .join(User, User.id == GymUser.user_id)
            .where(GymUser.gym_id == gym.id, User.email == "coach@fitnessos.demo")
        )
        members = list(
            await s.scalars(
                select(Member.id)
                .where(Member.gym_id == gym.id)
                .order_by(Member.member_code)
                .limit(4)
            )
        )
    if coach_gu is None:
        return
    svc = TrainerService(res)
    for i, member_id in enumerate(members):
        await svc.assign(ctx, coach_gu, member_id, "primary" if i < 3 else "secondary")  # type: ignore[arg-type]
    await svc.update_profile(
        ctx,  # type: ignore[arg-type]
        coach_gu,
        {
            "bio": "Strength and conditioning coach. Ten years of helping beginners lift safely.",
            "specializations": ["Strength", "Fat loss", "Mobility"],
            "certifications": [
                {"name": "Certified Personal Trainer", "issuer": "ACE", "year": 2019}
            ],
        },
    )
    tz = ZoneInfo(gym.timezone)
    today = local_today(gym.timezone)
    for days, hour, member_id in ((0, 18, members[0]), (1, 7, members[1])):
        start = datetime.combine(today + timedelta(days=days), time(hour), tzinfo=tz)
        await svc.create_session(
            ctx,  # type: ignore[arg-type]
            trainer_gu=coach_gu,
            member_id=member_id,
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            notes="Upper body strength",
        )


async def seed_workouts(res: Resources, ctx: "RequestContext") -> None:
    """A published 3-day full-body template assigned to the demo member (dev seed only)."""
    from app.modules.members.models import Member
    from app.modules.workouts.library import exercise_id
    from app.modules.workouts.schemas import WorkoutDayIn, WorkoutPlanDocIn
    from app.modules.workouts.service import WorkoutService

    def ex(
        name: str, sets: int, reps: str, rest: int, alts: tuple[str, ...] = ()
    ) -> dict[str, object]:
        return {
            "exercise_id": exercise_id(name),
            "sets": sets,
            "reps": reps,
            "rest_sec": rest,
            "alternative_exercise_ids": [exercise_id(a) for a in alts],
        }

    svc = WorkoutService(res)
    plan_id = await svc.create_plan(
        ctx,
        {
            "name": "Beginner Full Body (3 days)",
            "description": "Three full-body sessions a week.",
            "goal": "general",
            "level": "beginner",
            "kind": "template",
        },
    )
    doc = WorkoutPlanDocIn(
        weeks=6,
        split_name="Full body A/B/C",
        days=[
            WorkoutDayIn.model_validate(
                {
                    "title": "Day A",
                    "est_duration_min": 50,
                    "exercises": [
                        ex("Goblet Squat", 3, "10-12", 90, ("Leg Press",)),
                        ex(
                            "Dumbbell Bench Press",
                            3,
                            "8-10",
                            90,
                            ("Push-up", "Machine Chest Press"),
                        ),
                        ex("Lat Pulldown", 3, "10-12", 90),
                        ex("Plank", 3, "30s", 45),
                    ],
                }
            ),
            WorkoutDayIn.model_validate(
                {
                    "title": "Day B",
                    "est_duration_min": 50,
                    "exercises": [
                        ex("Romanian Deadlift", 3, "8-10", 120),
                        ex("Seated Dumbbell Shoulder Press", 3, "10", 90),
                        ex("Seated Cable Row", 3, "10-12", 90, ("One-arm Dumbbell Row",)),
                        ex("Dead Bug", 3, "10", 45),
                    ],
                }
            ),
            WorkoutDayIn.model_validate(
                {
                    "title": "Day C",
                    "est_duration_min": 45,
                    "exercises": [
                        ex("Walking Lunge", 3, "10 each", 90),
                        ex("Incline Dumbbell Press", 3, "10", 90),
                        ex("Chest-supported Row", 3, "12", 90),
                        ex("Stationary Bike", 1, "10 min", 0),
                    ],
                }
            ),
        ],
    )
    await svc.save_draft(ctx, plan_id, doc)
    await svc.publish(ctx, plan_id, "First version", False)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        member_id = await s.scalar(
            select(Member.id).where(Member.gym_id == ctx.tenant_id, Member.gym_user_id.is_not(None))
        )
    if member_id:
        await svc.assign(ctx, plan_id, [member_id], None)


if __name__ == "__main__":
    raise SystemExit(main())
