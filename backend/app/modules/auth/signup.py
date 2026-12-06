"""Self-serve gym signup with a trial (roadmap Q5). Disabled unless SELF_SIGNUP_ENABLED=true."""

import secrets

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ForbiddenError, ServiceUnavailableError
from app.core.identifiers import normalize_phone
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.auth.models import TokenScope, User
from app.modules.auth.service import AuthService, Client, Target, TokenBundle, validate_new_password
from app.modules.platform_admin.service import slugify
from app.modules.subscriptions.models import PlanStatus, SaasPlan
from app.modules.subscriptions.service import SubscriptionService
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Gym, GymUserKind
from app.schemas import StrictModel
from app.security import rate_limit as rl
from app.security.passwords import hash_password

SIGNUP_IP = rl.Limit("signup_ip", 5, 3600)


class SignupRequest(StrictModel):
    gym_name: str = Field(min_length=2, max_length=120)
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=1, max_length=128)


class SignupConfig(BaseModel):
    enabled: bool
    trial_days: int | None
    plan_name: str | None


async def signup_config(res: Resources) -> SignupConfig:
    if not res.settings.self_signup_enabled:
        return SignupConfig(enabled=False, trial_days=None, plan_name=None)
    async with res.db.global_transaction() as s:
        plan = await _plan(s, res)
    if plan is None:
        return SignupConfig(enabled=False, trial_days=None, plan_name=None)
    return SignupConfig(enabled=True, trial_days=plan.trial_days, plan_name=plan.name)


async def _plan(s: AsyncSession, res: Resources) -> SaasPlan | None:
    plan: SaasPlan | None = await s.scalar(
        select(SaasPlan).where(
            SaasPlan.code == res.settings.self_signup_plan_code,
            SaasPlan.status == PlanStatus.ACTIVE,
            SaasPlan.trial_days > 0,
        )
    )
    return plan


async def register_gym(res: Resources, body: SignupRequest, client: Client) -> TokenBundle:
    if not res.settings.self_signup_enabled:
        raise ForbiddenError("Self-service signup is not available", code="SIGNUP_DISABLED")
    await rl.RateLimiter(res.redis).hit(SIGNUP_IP, client.ip or "unknown")
    email = str(body.email).lower()
    phone = (
        normalize_phone(body.phone, res.settings.default_phone_country_code) if body.phone else None
    )
    validate_new_password(body.password, email, phone, body.full_name)
    password_hash = await hash_password(body.password)

    async with res.db.global_transaction() as s:
        if await s.scalar(select(User.id).where(User.email == email)):
            raise ConflictError(
                "An account with this email exists. Sign in instead.", code="ACCOUNT_EXISTS"
            )
        plan = await _plan(s, res)
        if plan is None:
            raise ServiceUnavailableError("Signup is temporarily unavailable")
        slug = slugify(body.gym_name)
        if await s.scalar(select(Gym.id).where(Gym.slug == slug)):
            slug = f"{slug[:58]}-{secrets.token_hex(2)}"
        user = User(
            email=email,
            phone=phone,
            full_name=body.full_name,
            password_hash=password_hash,
        )
        s.add(user)
        await s.flush()
    plan_id = plan.id
    holder: dict[str, object] = {}

    async def hook(s: AsyncSession, gym: Gym) -> None:
        gym_user = await tenants.add_gym_user(
            s, gym_id=gym.id, user_id=user.id, kind=GymUserKind.OWNER, created_by=user.id
        )
        holder["gym_user"] = gym_user
        await SubscriptionService(res).assign_plan(
            actor=user.id,
            gym_id=gym.id,
            plan_id=plan_id,
            price_id=None,
            start_trial=True,
            session=s,
        )
        await audit.record(
            s,
            "gym.self_signup",
            gym_id=gym.id,
            actor_user_id=user.id,
            entity_type="gym",
            entity_id=gym.id,
            ip=client.ip,
        )

    gym = await tenants.create_gym(
        res.db,
        name=body.gym_name,
        slug=slug,
        contact_email=email,
        created_by=user.id,
        session_hook=hook,
    )
    gym_user = holder["gym_user"]
    target = Target(TokenScope.TENANT, gym.id, gym_user.id, GymUserKind.OWNER)  # type: ignore[attr-defined]
    return await AuthService(res).start_session(user, target, client)
