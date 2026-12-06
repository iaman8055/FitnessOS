"""Request context + route guards (ARCHITECTURE §4 Layer 1, SECURITY.md §3).

Every request that isn't public resolves a ``RequestContext`` from the access token:

1. Verify the JWT (signature, kid, exp, iss, aud).
2. One Redis round trip: cached context, gym/user authz versions, session-revoked marker, and
   the per-user API rate-limit counter.
3. On a cache miss (or Redis down) load from PostgreSQL: session not revoked, user active,
   platform flag, and — for tenant tokens — an active ``gym_users`` row in that gym, the gym's
   status, roles and permissions. The tenant comes ONLY from the verified token.

Guards are FastAPI dependencies carrying a ``__fos_guard__`` marker; a startup-independent unit
test (tests/unit/test_route_audit.py) fails if any API route has no guard (default deny).
"""

import contextlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Annotated, Any

import structlog
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.clock import utcnow
from app.core.errors import AppError, ForbiddenError, UnauthenticatedError
from app.core.request_context import get_request_id, set_support_session
from app.core.resources import Resources, get_resources
from app.modules.auth.models import AuthSession, TokenScope, User, UserStatus
from app.modules.staff.models import GymUserRole, Role, RolePermission
from app.modules.tenants.models import Gym, GymStatus, GymUser, GymUserKind, GymUserStatus
from app.security.permissions import template_permissions
from app.security.rate_limit import RateLimitedError
from app.security.tokens import AccessClaims, decode_access_token

logger = structlog.stdlib.get_logger(__name__)

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Gym states in which writes are blocked for everyone (owners keep read access to pay/export).
WRITE_BLOCKED_STATUSES = frozenset({GymStatus.SUSPENDED, GymStatus.EXPIRED})
# Gym states in which members and trainers can't sign in at all.
LOGIN_BLOCKED_FOR_MEMBERS = frozenset({GymStatus.SUSPENDED})


class GymSuspendedError(AppError):
    status_code, code, title = 403, "GYM_SUSPENDED", "Gym access is suspended"


class SessionRevokedError(UnauthenticatedError):
    code = "SESSION_REVOKED"


@dataclass(frozen=True, slots=True)
class RequestContext:
    user_id: uuid.UUID
    session_id: uuid.UUID
    scope: TokenScope
    is_platform_admin: bool
    gym_id: uuid.UUID | None = None
    gym_user_id: uuid.UUID | None = None
    gym_status: str | None = None
    kind: str | None = None
    role_ids: tuple[uuid.UUID, ...] = ()
    permissions: frozenset[str] = field(default_factory=frozenset)
    branch_scope: tuple[uuid.UUID, ...] | None = None
    support_session_id: uuid.UUID | None = None
    support_mode: str | None = None
    ip: str | None = None
    user_agent: str | None = None

    @property
    def is_tenant(self) -> bool:
        return self.scope == TokenScope.TENANT and self.gym_id is not None

    @property
    def tenant_id(self) -> uuid.UUID:
        """The bound gym. Only call behind a tenant guard."""
        if self.gym_id is None:
            raise ForbiddenError("A gym must be selected for this action")
        return self.gym_id

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    # --- cache serialisation (request-specific fields are not cached) ---------------------
    def to_cache(self, gym_version: str, user_version: str) -> str:
        data = asdict(self)
        data.pop("ip")
        data.pop("user_agent")
        data["permissions"] = sorted(self.permissions)
        data["gv"], data["uv"] = gym_version, user_version
        return json.dumps(data, default=str)

    @classmethod
    def from_cache(cls, raw: str) -> tuple["RequestContext", str, str]:
        d: dict[str, Any] = json.loads(raw)
        gv, uv = str(d.pop("gv")), str(d.pop("uv"))

        def _uuid(v: str | None) -> uuid.UUID | None:
            return uuid.UUID(v) if v else None

        ctx = cls(
            user_id=uuid.UUID(d["user_id"]),
            session_id=uuid.UUID(d["session_id"]),
            scope=TokenScope(d["scope"]),
            is_platform_admin=bool(d["is_platform_admin"]),
            gym_id=_uuid(d["gym_id"]),
            gym_user_id=_uuid(d["gym_user_id"]),
            gym_status=d["gym_status"],
            kind=d["kind"],
            role_ids=tuple(uuid.UUID(r) for r in d["role_ids"]),
            permissions=frozenset(d["permissions"]),
            branch_scope=(
                tuple(uuid.UUID(b) for b in d["branch_scope"])
                if d["branch_scope"] is not None
                else None
            ),
            support_session_id=_uuid(d.get("support_session_id")),
            support_mode=d.get("support_mode"),
        )
        return ctx, gv, uv


# --- Authz cache keys ----------------------------------------------------------------------


def _ctx_key(c: AccessClaims) -> str:
    member = c.gym_user_id or (f"sup-{c.support_session_id}" if c.support_session_id else "-")
    return f"fos:ctx:{c.session_id}:{c.gym_id or '-'}:{member}"


def gym_version_key(gym_id: uuid.UUID | None) -> str:
    return f"fos:authz:gymver:{gym_id or '-'}"


def user_version_key(user_id: uuid.UUID) -> str:
    return f"fos:authz:userver:{user_id}"


def revoked_session_key(session_id: uuid.UUID) -> str:
    return f"fos:authz:sid_revoked:{session_id}"


class AuthzCache:
    """Invalidation API for code that changes who can do what. Every call is best-effort: the
    DB is the source of truth and cached entries expire after ``authz_cache_ttl_seconds``."""

    def __init__(self, res: Resources) -> None:
        self._redis = res.redis
        self._ttl = res.settings.access_token_ttl_seconds + 60

    async def revoke_sessions(self, session_ids: list[uuid.UUID]) -> None:
        if not session_ids:
            return
        try:
            async with self._redis.pipeline(transaction=False) as pipe:
                for sid in session_ids:
                    pipe.set(revoked_session_key(sid), "1", ex=self._ttl)
                await pipe.execute()
        except RedisError as exc:
            logger.warning("authz_cache_unavailable", op="revoke", error=type(exc).__name__)

    async def bump_user(self, user_id: uuid.UUID) -> None:
        await self._incr(user_version_key(user_id))

    async def bump_gym(self, gym_id: uuid.UUID) -> None:
        await self._incr(gym_version_key(gym_id))

    async def _incr(self, key: str) -> None:
        try:
            await self._redis.incr(key)
        except RedisError as exc:
            logger.warning("authz_cache_unavailable", op="bump", error=type(exc).__name__)


# --- Loading -------------------------------------------------------------------------------


async def load_context_from_db(res: Resources, claims: AccessClaims) -> RequestContext:
    async with res.db.global_transaction() as s:
        row = (
            await s.execute(
                select(AuthSession.revoked_at, User.status, User.is_platform_admin)
                .join(User, User.id == AuthSession.user_id)
                .where(AuthSession.id == claims.session_id, AuthSession.user_id == claims.user_id)
            )
        ).one_or_none()
    if row is None or row.revoked_at is not None:
        raise SessionRevokedError("Your session has ended. Sign in again.")
    if row.status != UserStatus.ACTIVE:
        raise UnauthenticatedError("This account is disabled")
    base = RequestContext(
        user_id=claims.user_id,
        session_id=claims.session_id,
        scope=claims.scope,
        is_platform_admin=row.is_platform_admin,
    )
    if claims.scope == TokenScope.PLATFORM:
        if not row.is_platform_admin:
            raise UnauthenticatedError("Invalid access token")
        return base
    if claims.scope == TokenScope.USER:
        return base

    assert claims.gym_id is not None
    if claims.support_session_id is not None:
        if not row.is_platform_admin:
            raise UnauthenticatedError("Invalid access token")
        return await load_support_context(res, base, claims.gym_id, claims.support_session_id)
    assert claims.gym_user_id is not None
    return await load_tenant_context(res, base, claims.gym_id, claims.gym_user_id)


class SupportSessionEndedError(UnauthenticatedError):
    code = "SUPPORT_SESSION_ENDED"


async def load_support_context(
    res: Resources, base: RequestContext, gym_id: uuid.UUID, support_session_id: uuid.UUID
) -> RequestContext:
    """Platform admin inside a gym: owner-level visibility, writes only in ``write`` mode."""
    from app.modules.platform_admin.models import SupportSession  # avoid import cycle

    async with res.db.global_transaction() as s:
        row = (
            await s.execute(
                select(SupportSession, Gym.status)
                .join(Gym, Gym.id == SupportSession.gym_id)
                .where(
                    SupportSession.id == support_session_id,
                    SupportSession.gym_id == gym_id,
                    SupportSession.admin_user_id == base.user_id,
                )
            )
        ).one_or_none()
    if row is None:
        raise SupportSessionEndedError("Support session not found")
    support, gym_status = row.tuple()
    if support.ended_at is not None or support.expires_at <= utcnow():
        raise SupportSessionEndedError("The support session has ended")
    return RequestContext(
        user_id=base.user_id,
        session_id=base.session_id,
        scope=TokenScope.TENANT,
        is_platform_admin=True,
        gym_id=gym_id,
        gym_status=gym_status,
        kind="support",
        permissions=template_permissions("owner"),
        support_session_id=support.id,
        support_mode=support.mode,
    )


async def load_tenant_context(
    res: Resources, base: RequestContext, gym_id: uuid.UUID, gym_user_id: uuid.UUID
) -> RequestContext:
    async with res.db.tenant_transaction(gym_id) as s:
        member = (
            await s.execute(
                select(GymUser.kind, GymUser.status, GymUser.branch_scope, Gym.status)
                .join(Gym, Gym.id == GymUser.gym_id)
                .where(
                    GymUser.id == gym_user_id,
                    GymUser.gym_id == gym_id,
                    GymUser.user_id == base.user_id,
                )
            )
        ).one_or_none()
        if member is None or member.status != GymUserStatus.ACTIVE:
            raise UnauthenticatedError("You no longer have access to this gym")
        kind, gym_status = member.kind, member[3]
        if gym_status == GymStatus.CLOSED:
            raise GymSuspendedError("This gym's account is closed")
        if gym_status in LOGIN_BLOCKED_FOR_MEMBERS and kind in (
            GymUserKind.MEMBER,
            GymUserKind.TRAINER,
        ):
            raise GymSuspendedError("This gym's account is suspended. Contact the gym.")

        roles = (
            await s.execute(
                select(Role.id, Role.is_system, Role.template_key)
                .join(GymUserRole, GymUserRole.role_id == Role.id)
                .where(GymUserRole.gym_user_id == gym_user_id, GymUserRole.gym_id == gym_id)
            )
        ).all()
        permissions: set[str] = set()
        custom_role_ids = []
        for role in roles:
            if role.is_system and role.template_key:
                permissions |= template_permissions(role.template_key)
            else:
                custom_role_ids.append(role.id)
        if custom_role_ids:
            keys = await s.scalars(
                select(RolePermission.permission_key).where(
                    RolePermission.gym_id == gym_id, RolePermission.role_id.in_(custom_role_ids)
                )
            )
            permissions |= set(keys)

    return RequestContext(
        user_id=base.user_id,
        session_id=base.session_id,
        scope=TokenScope.TENANT,
        is_platform_admin=base.is_platform_admin,
        gym_id=gym_id,
        gym_user_id=gym_user_id,
        gym_status=gym_status,
        kind=kind,
        role_ids=tuple(r.id for r in roles),
        permissions=frozenset(permissions),
        branch_scope=tuple(member.branch_scope) if member.branch_scope is not None else None,
    )


def _client(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, (ua[:256] if ua else None)


async def _resolve(res: Resources, claims: AccessClaims) -> RequestContext:
    s = res.settings
    ctx_key = _ctx_key(claims)
    rl_key = f"fos:rl:api_user:{claims.user_id}:{int(time.time()) // 60}"
    cached: str | None = None
    gym_version = user_version = "0"
    try:
        async with res.redis.pipeline(transaction=False) as pipe:
            pipe.mget(
                ctx_key,
                gym_version_key(claims.gym_id),
                user_version_key(claims.user_id),
                revoked_session_key(claims.session_id),
            )
            pipe.incr(rl_key)
            pipe.expire(rl_key, 120, nx=True)
            (cached, gv, uv, revoked), hits, _ = await pipe.execute()
        gym_version, user_version = gv or "0", uv or "0"
        if revoked:
            raise SessionRevokedError("Your session has ended. Sign in again.")
        if int(hits) > s.api_rate_limit_per_minute:
            raise RateLimitedError(60, "Too many requests. Slow down and try again shortly.")
    except RedisError as exc:
        logger.warning("authz_cache_unavailable", op="resolve", error=type(exc).__name__)
        return await load_context_from_db(res, claims)

    if cached:
        try:
            ctx, cgv, cuv = RequestContext.from_cache(cached)
            if cgv == gym_version and cuv == user_version:
                return ctx
        except (ValueError, KeyError, TypeError):
            pass  # corrupt/old-format entry → reload

    ctx = await load_context_from_db(res, claims)
    with contextlib.suppress(RedisError):
        await res.redis.set(
            ctx_key, ctx.to_cache(gym_version, user_version), ex=s.authz_cache_ttl_seconds
        )
    return ctx


async def get_context(
    request: Request,
    res: Annotated[Resources, Depends(get_resources)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> RequestContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthenticatedError("Sign in to continue")
    claims = decode_access_token(res.settings, credentials.credentials)
    ctx = await _resolve(res, claims)
    ip, ua = _client(request)
    ctx = RequestContext(**{**_fields(ctx), "ip": ip, "user_agent": ua})
    request.state.ctx = ctx
    set_support_session(ctx.support_session_id)
    structlog.contextvars.bind_contextvars(
        user_id=str(ctx.user_id), gym_id=str(ctx.gym_id) if ctx.gym_id else None
    )
    return ctx


def _fields(ctx: RequestContext) -> dict[str, Any]:
    return {f: getattr(ctx, f) for f in ctx.__dataclass_fields__}


# --- Guards --------------------------------------------------------------------------------

Guard = Callable[..., Awaitable[RequestContext | None]]


def _mark(fn: Guard, kind: str, detail: str | None = None) -> Guard:
    fn.__fos_guard__ = (kind, detail)  # type: ignore[attr-defined]
    return fn


async def _public() -> None:
    return None


public = _mark(_public, "public")
"""Explicitly unauthenticated endpoint (login, refresh, password reset…)."""


async def _authenticated(
    ctx: Annotated[RequestContext, Depends(get_context)],
) -> RequestContext:
    return ctx


authenticated = _mark(_authenticated, "authenticated")
"""Any signed-in session, any scope (``/auth/me``, ``/auth/sessions``…)."""


async def _platform(ctx: Annotated[RequestContext, Depends(get_context)]) -> RequestContext:
    if ctx.scope != TokenScope.PLATFORM or not ctx.is_platform_admin:
        raise ForbiddenError("Platform administrator access required")
    return ctx


platform_admin = _mark(_platform, "platform")


async def _tenant_user(ctx: Annotated[RequestContext, Depends(get_context)]) -> RequestContext:
    if not ctx.is_tenant:
        raise ForbiddenError("Select a gym to continue")
    return ctx


tenant_user = _mark(_tenant_user, "tenant")
"""Any signed-in user of the bound gym (read-only, non-sensitive gym info such as its name)."""


def require_permission(permission: str) -> Guard:
    """Tenant-scoped endpoint guarded by a permission key. Also enforces gym write blocks."""

    async def guard(
        request: Request, ctx: Annotated[RequestContext, Depends(get_context)]
    ) -> RequestContext:
        if not ctx.is_tenant:
            raise ForbiddenError("Select a gym to continue")
        if request.method not in SAFE_METHODS:
            if ctx.gym_status in WRITE_BLOCKED_STATUSES:
                raise GymSuspendedError("This gym is read-only until its subscription is restored")
            if ctx.support_session_id is not None and ctx.support_mode != "write":
                raise ForbiddenError("This support session is read-only", code="SUPPORT_READ_ONLY")
        if not ctx.has(permission):
            raise ForbiddenError("You don't have permission to do this")
        structlog.contextvars.bind_contextvars(permission=permission)
        return ctx

    guard.__name__ = f"require_{permission.replace('.', '_')}"
    return _mark(guard, "permission", permission)


def audit_meta(ctx: RequestContext) -> dict[str, Any]:
    return {"ip": ctx.ip, "request_id": get_request_id()}


def require_any_permission(*permissions: str) -> Guard:
    """Tenant guard satisfied by any one of ``permissions``. The handler must then apply the
    matching resource policy (e.g. ``members.read_assigned`` → only assigned members)."""
    singles = [require_permission(p) for p in permissions]

    async def guard(
        request: Request, ctx: Annotated[RequestContext, Depends(get_context)]
    ) -> RequestContext:
        held = [p for p in permissions if ctx.has(p)]
        if not held:
            if not ctx.is_tenant:
                raise ForbiddenError("Select a gym to continue")
            raise ForbiddenError("You don't have permission to do this")
        # Re-use the single-permission guard for gym status / support-mode write blocks.
        checked = await singles[permissions.index(held[0])](request, ctx)
        assert checked is not None
        return checked

    guard.__name__ = "require_any_" + "_or_".join(p.replace(".", "_") for p in permissions)
    return _mark(guard, "permission", " | ".join(permissions))
