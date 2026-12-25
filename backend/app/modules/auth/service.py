"""Authentication flows (SECURITY.md §2).

Sessions are refresh-token families. Every refresh rotates the token; presenting an already
rotated token revokes the whole session (likely theft) and is audited.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import AppError, ForbiddenError, NotFoundError, UnauthenticatedError
from app.core.identifiers import classify_identifier
from app.core.resources import Resources
from app.integrations.email import templates as email_tpl
from app.integrations.email.base import OutgoingEmail
from app.modules.audit import service as audit
from app.modules.auth.models import (
    AuthSession,
    PasswordResetToken,
    RefreshToken,
    TokenScope,
    User,
    UserStatus,
)
from app.modules.tenants import service as tenants
from app.modules.tenants.models import GymStatus, GymUser, GymUserKind, GymUserStatus
from app.security import rate_limit as rl
from app.security.context import (
    LOGIN_BLOCKED_FOR_MEMBERS,
    AuthzCache,
    GymSuspendedError,
    RequestContext,
    load_support_context,
    load_tenant_context,
)
from app.security.passwords import (
    PasswordPolicyError,
    check_policy,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.security.tokens import digest, issue_access_token, new_secret

logger = structlog.stdlib.get_logger(__name__)


class InvalidCredentialsError(UnauthenticatedError):
    code, title = "INVALID_CREDENTIALS", "Invalid credentials"


class InvalidRefreshError(UnauthenticatedError):
    code, title = "INVALID_REFRESH_TOKEN", "Session expired"


class NoAccessError(ForbiddenError):
    code, title = "NO_ACCESS", "No access"


class InvalidTokenError(AppError):
    status_code, code, title = 400, "INVALID_TOKEN", "Invalid or expired link"


class PasswordRejectedError(AppError):
    status_code, code, title = 422, "PASSWORD_REJECTED", "Password not accepted"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.extra = {"errors": [{"field": "password", "message": detail, "code": "policy"}]}


@dataclass(frozen=True, slots=True)
class TokenBundle:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    scope: TokenScope
    gym_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class Target:
    scope: TokenScope
    gym_id: uuid.UUID | None = None
    gym_user_id: uuid.UUID | None = None
    kind: str | None = None
    support_session_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Client:
    ip: str | None
    user_agent: str | None


def validate_new_password(password: str, *identifiers: str | None) -> None:
    try:
        check_policy(password, identifiers=identifiers)
    except PasswordPolicyError as exc:
        raise PasswordRejectedError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class MeData:
    user: User
    memberships: list[tenants.Membership]
    gym: Any | None  # tenants.models.Gym
    support: Any | None  # platform_admin.models.SupportSession


class AuthService:
    def __init__(self, res: Resources) -> None:
        self.res = res
        self.settings = res.settings
        self.limiter = rl.RateLimiter(res.redis)
        self.cache = AuthzCache(res)

    # --- helpers -----------------------------------------------------------------------

    @asynccontextmanager
    async def _tx(self, gym_id: uuid.UUID | None) -> AsyncIterator[AsyncSession]:
        if gym_id is None:
            async with self.res.db.global_transaction() as s:
                yield s
        else:
            async with self.res.db.tenant_transaction(gym_id) as s:
                yield s

    def _ttl(self, target: Target) -> timedelta:
        if target.kind == GymUserKind.MEMBER:
            return timedelta(days=self.settings.refresh_ttl_member_days)
        return timedelta(days=self.settings.refresh_ttl_staff_days)

    async def _find_user(self, identifier: str) -> User | None:
        parsed = classify_identifier(identifier, self.settings.default_phone_country_code)
        if parsed is None:
            return None
        kind, value = parsed
        column = User.email if kind == "email" else User.phone
        async with self.res.db.global_transaction() as s:
            user: User | None = await s.scalar(select(User).where(column == value))
            return user

    async def _choose_target(
        self, user: User, requested_gym: uuid.UUID | None, *, allow_user_scope: bool = True
    ) -> Target:
        async with self.res.db.user_transaction(user.id) as s:
            memberships = [
                m
                for m in await tenants.list_memberships(s, user.id)
                if m.status == GymUserStatus.ACTIVE and m.gym_status != GymStatus.CLOSED
            ]

        def to_target(m: tenants.Membership) -> Target:
            if m.gym_status in LOGIN_BLOCKED_FOR_MEMBERS and m.kind in (
                GymUserKind.MEMBER,
                GymUserKind.TRAINER,
            ):
                raise GymSuspendedError("This gym's account is suspended. Contact the gym.")
            return Target(TokenScope.TENANT, m.gym_id, m.gym_user_id, m.kind)

        if requested_gym is not None:
            match = next((m for m in memberships if m.gym_id == requested_gym), None)
            if match is None:
                raise NoAccessError("You don't have access to that gym")
            return to_target(match)
        if user.is_platform_admin:
            return Target(TokenScope.PLATFORM)
        if len(memberships) == 1:
            return to_target(memberships[0])
        if memberships and allow_user_scope:
            return Target(TokenScope.USER)
        raise NoAccessError("Your account isn't linked to an active gym. Contact your gym.")

    async def _new_refresh(
        self, s: AsyncSession, session_id: uuid.UUID, expires_at: datetime
    ) -> tuple[str, uuid.UUID]:
        secret = new_secret()
        token = RefreshToken(
            session_id=session_id, token_hash=digest(secret), expires_at=expires_at
        )
        s.add(token)
        await s.flush()
        return secret, token.id

    def _bundle(
        self, user_id: uuid.UUID, session: AuthSession, target: Target, refresh: str
    ) -> TokenBundle:
        access, access_exp = issue_access_token(
            self.settings,
            user_id=user_id,
            session_id=session.id,
            scope=target.scope,
            gym_id=target.gym_id,
            gym_user_id=target.gym_user_id,
            support_session_id=target.support_session_id,
        )
        return TokenBundle(
            access_token=access,
            access_expires_at=access_exp,
            refresh_token=refresh,
            refresh_expires_at=session.expires_at,
            scope=target.scope,
            gym_id=target.gym_id,
        )

    async def _revoke(
        self, s: AsyncSession, sessions: list[AuthSession], reason: str
    ) -> list[uuid.UUID]:
        now = utcnow()
        ids = []
        for sess in sessions:
            if sess.revoked_at is None:
                sess.revoked_at, sess.revoke_reason = now, reason
                ids.append(sess.id)
        await s.flush()
        return ids

    async def _revoke_all_for_user(
        self, s: AsyncSession, user_id: uuid.UUID, reason: str, keep: uuid.UUID | None = None
    ) -> list[uuid.UUID]:
        q = select(AuthSession).where(
            AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
        )
        if keep is not None:
            q = q.where(AuthSession.id != keep)
        return await self._revoke(s, list(await s.scalars(q)), reason)

    # --- login -------------------------------------------------------------------------

    async def login(
        self, identifier: str, password: str, gym_id: uuid.UUID | None, client: Client
    ) -> TokenBundle:
        ip = client.ip or "unknown"
        subject = rl.hash_identifier(identifier)
        await self.limiter.hit(rl.LOGIN_IP, ip)
        await self.limiter.check(rl.LOGIN_IP_IDENTIFIER, f"{ip}:{subject}")
        await self.limiter.check(rl.LOGIN_IDENTIFIER, subject)

        user = await self._find_user(identifier)
        ok = await verify_password(user.password_hash if user else None, password)
        if not ok or user is None:
            await self.limiter.hit(rl.LOGIN_IP_IDENTIFIER, f"{ip}:{subject}")
            await self.limiter.hit(rl.LOGIN_IDENTIFIER, subject)
            async with self.res.db.global_transaction() as s:
                await audit.record(
                    s,
                    "auth.login.failed",
                    gym_id=None,
                    actor_user_id=user.id if user else None,
                    changes={"reason": "bad_password" if user else "unknown_identifier"},
                    ip=client.ip,
                )
            raise InvalidCredentialsError("Email/phone or password is incorrect")
        if user.status != UserStatus.ACTIVE:
            raise ForbiddenError("This account is disabled", code="ACCOUNT_DISABLED")

        target = await self._choose_target(user, gym_id)
        bundle = await self.start_session(user, target, client)
        await self.limiter.reset(rl.LOGIN_IP_IDENTIFIER, f"{ip}:{subject}")
        if needs_rehash(user.password_hash or ""):
            new_hash = await hash_password(password)
            async with self.res.db.global_transaction() as s:
                await s.execute(
                    update(User).where(User.id == user.id).values(password_hash=new_hash)
                )
        return bundle

    async def start_session(self, user: User, target: Target, client: Client) -> TokenBundle:
        now = utcnow()
        async with self._tx(target.gym_id) as s:
            session = AuthSession(
                user_id=user.id,
                gym_id=target.gym_id,
                gym_user_id=target.gym_user_id,
                scope=target.scope,
                last_used_at=now,
                expires_at=now + self._ttl(target),
                ip=client.ip,
                user_agent=client.user_agent,
            )
            s.add(session)
            await s.flush()
            refresh, _ = await self._new_refresh(s, session.id, session.expires_at)
            await s.execute(update(User).where(User.id == user.id).values(last_login_at=now))
            if target.gym_user_id is not None:
                await s.execute(
                    update(GymUser)
                    .where(GymUser.id == target.gym_user_id, GymUser.gym_id == target.gym_id)
                    .values(last_login_at=now)
                )
            await audit.record(
                s,
                "auth.login.succeeded",
                gym_id=target.gym_id,
                actor_user_id=user.id,
                entity_type="auth_session",
                entity_id=session.id,
                changes={"scope": target.scope.value},
                ip=client.ip,
            )
        return self._bundle(user.id, session, target, refresh)

    # --- refresh -----------------------------------------------------------------------

    async def refresh(self, refresh_secret: str, client: Client) -> TokenBundle:
        now = utcnow()
        async with self.res.db.global_transaction() as s:
            row = (
                await s.execute(
                    select(RefreshToken, AuthSession, User)
                    .join(AuthSession, AuthSession.id == RefreshToken.session_id)
                    .join(User, User.id == AuthSession.user_id)
                    .where(RefreshToken.token_hash == digest(refresh_secret))
                    .with_for_update(of=[RefreshToken, AuthSession])
                )
            ).one_or_none()
            if row is None:
                raise InvalidRefreshError("Your session has expired. Sign in again.")
            token, session, user = row.tuple()

            if token.rotated_at is not None:
                revoked = await self._revoke(s, [session], "refresh_reuse")
                reuse = True
            else:
                reuse = False
                revoked = []
        if reuse:
            await self.cache.revoke_sessions(revoked)
            async with self._tx(session.gym_id) as s:
                await audit.record(
                    s,
                    "auth.refresh.reuse_detected",
                    gym_id=session.gym_id,
                    actor_user_id=user.id,
                    entity_type="auth_session",
                    entity_id=session.id,
                    ip=client.ip,
                )
            logger.warning("refresh_token_reuse_detected", session_id=str(session.id))
            raise InvalidRefreshError("Your session has ended for security reasons. Sign in again.")

        if (
            session.revoked_at is not None
            or session.expires_at <= now
            or token.expires_at <= now
            or user.status != UserStatus.ACTIVE
        ):
            raise InvalidRefreshError("Your session has expired. Sign in again.")
        await self.limiter.hit(rl.REFRESH_SESSION, str(session.id))

        target = Target(TokenScope(session.scope), session.gym_id, session.gym_user_id)
        if target.scope == TokenScope.TENANT and session.support_session_id is not None:
            assert session.gym_id is not None
            base = RequestContext(
                user_id=user.id,
                session_id=session.id,
                scope=TokenScope.TENANT,
                is_platform_admin=user.is_platform_admin,
            )
            try:
                if not user.is_platform_admin:
                    raise UnauthenticatedError("Platform access was removed")
                await load_support_context(
                    self.res, base, session.gym_id, session.support_session_id
                )
                target = Target(
                    TokenScope.TENANT,
                    session.gym_id,
                    kind="support",
                    support_session_id=session.support_session_id,
                )
            except UnauthenticatedError:
                # Support time is up: fall back to the admin's platform console session.
                if not user.is_platform_admin:
                    raise InvalidRefreshError("Your session has expired. Sign in again.") from None
                target = Target(TokenScope.PLATFORM)
        elif target.scope == TokenScope.TENANT:
            assert session.gym_id is not None and session.gym_user_id is not None
            base = RequestContext(
                user_id=user.id,
                session_id=session.id,
                scope=TokenScope.TENANT,
                is_platform_admin=user.is_platform_admin,
            )
            try:
                ctx = await load_tenant_context(self.res, base, session.gym_id, session.gym_user_id)
            except UnauthenticatedError as exc:
                raise InvalidRefreshError(exc.detail) from exc
            target = Target(TokenScope.TENANT, session.gym_id, session.gym_user_id, ctx.kind)
        elif target.scope == TokenScope.PLATFORM and not user.is_platform_admin:
            raise InvalidRefreshError("Your session has expired. Sign in again.")

        async with self.res.db.global_transaction() as s:
            session = await s.get_one(AuthSession, session.id, with_for_update=True)
            token = await s.get_one(RefreshToken, token.id, with_for_update=True)
            if token.rotated_at is not None or session.revoked_at is not None:
                raise InvalidRefreshError("Your session has expired. Sign in again.")
            session.last_used_at = now
            session.expires_at = now + self._ttl(target)
            session.scope, session.gym_id = target.scope, target.gym_id
            session.gym_user_id, session.support_session_id = (
                target.gym_user_id,
                target.support_session_id,
            )
            secret, successor = await self._new_refresh(s, session.id, session.expires_at)
            token.rotated_at, token.replaced_by_id = now, successor
        return self._bundle(user.id, session, target, secret)

    # --- logout / sessions -------------------------------------------------------------

    async def logout(self, refresh_secret: str | None, client: Client) -> None:
        if not refresh_secret:
            return
        async with self.res.db.global_transaction() as s:
            session = await s.scalar(
                select(AuthSession)
                .join(RefreshToken, RefreshToken.session_id == AuthSession.id)
                .where(RefreshToken.token_hash == digest(refresh_secret))
            )
            if session is None:
                return
            revoked = await self._revoke(s, [session], "logout")
        await self.cache.revoke_sessions(revoked)
        if revoked:
            async with self._tx(session.gym_id) as s:
                await audit.record(
                    s,
                    "auth.logout",
                    gym_id=session.gym_id,
                    actor_user_id=session.user_id,
                    entity_type="auth_session",
                    entity_id=session.id,
                    ip=client.ip,
                )

    async def logout_all(self, ctx: RequestContext) -> None:
        async with self.res.db.global_transaction() as s:
            revoked = await self._revoke_all_for_user(s, ctx.user_id, "logout_all")
        await self.cache.revoke_sessions(revoked)
        async with self._tx(ctx.gym_id) as s:
            await audit.record(
                s,
                "auth.logout_all",
                gym_id=ctx.gym_id,
                actor_user_id=ctx.user_id,
                changes={"sessions_revoked": len(revoked)},
                ip=ctx.ip,
            )

    async def list_sessions(self, ctx: RequestContext) -> list[AuthSession]:
        async with self.res.db.global_transaction() as s:
            rows = await s.scalars(
                select(AuthSession)
                .where(
                    AuthSession.user_id == ctx.user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > utcnow(),
                )
                .order_by(AuthSession.last_used_at.desc())
            )
            return list(rows)

    async def revoke_session(self, ctx: RequestContext, session_id: uuid.UUID) -> None:
        async with self.res.db.global_transaction() as s:
            session = await s.scalar(
                select(AuthSession).where(
                    AuthSession.id == session_id, AuthSession.user_id == ctx.user_id
                )
            )
            if session is None:
                raise NotFoundError("Session not found")
            revoked = await self._revoke(s, [session], "revoked_by_user")
        await self.cache.revoke_sessions(revoked)
        async with self._tx(ctx.gym_id) as s:
            await audit.record(
                s,
                "auth.session.revoked",
                gym_id=ctx.gym_id,
                actor_user_id=ctx.user_id,
                entity_type="auth_session",
                entity_id=session_id,
                ip=ctx.ip,
            )

    # --- tenant switching --------------------------------------------------------------

    async def switch_tenant(self, ctx: RequestContext, gym_id: uuid.UUID | None) -> TokenBundle:
        async with self.res.db.global_transaction() as s:
            user = await s.get_one(User, ctx.user_id)
        if gym_id is None:
            if not user.is_platform_admin:
                raise ForbiddenError("Platform administrator access required")
            target = Target(TokenScope.PLATFORM)
        else:
            target = await self._choose_target(user, gym_id)
        return await self.retarget_session(ctx, target, "auth.tenant_switched")

    async def retarget_session(
        self,
        ctx: RequestContext,
        target: Target,
        action: str,
        changes: dict[str, str] | None = None,
    ) -> TokenBundle:
        """Point the caller's session at a new scope/gym and issue a fresh token pair. Leaving a
        support session ends it."""
        from app.modules.platform_admin.models import SupportSession

        now = utcnow()
        async with self.res.db.global_transaction() as s:
            user = await s.get_one(User, ctx.user_id)
            session = await s.get_one(AuthSession, ctx.session_id, with_for_update=True)
            if session.revoked_at is not None:
                raise UnauthenticatedError("Your session has ended. Sign in again.")
            previous_support = session.support_session_id
            if previous_support is not None and previous_support != target.support_session_id:
                await s.execute(
                    update(SupportSession)
                    .where(SupportSession.id == previous_support, SupportSession.ended_at.is_(None))
                    .values(ended_at=now, end_reason="left")
                )
            session.support_session_id = target.support_session_id
            # Old refresh tokens die with the switch; the new cookie replaces them.
            await s.execute(
                update(RefreshToken)
                .where(RefreshToken.session_id == session.id, RefreshToken.rotated_at.is_(None))
                .values(rotated_at=now)
            )
            session.gym_id, session.gym_user_id = target.gym_id, target.gym_user_id
            session.scope, session.last_used_at = target.scope, now
            session.expires_at = now + self._ttl(target)
            secret, _ = await self._new_refresh(s, session.id, session.expires_at)
        async with self._tx(target.gym_id) as s:
            await audit.record(
                s,
                action,
                gym_id=target.gym_id,
                actor_user_id=ctx.user_id,
                entity_type="auth_session",
                entity_id=session.id,
                changes={"scope": target.scope.value, **(changes or {})},
                ip=ctx.ip,
            )
        return self._bundle(user.id, session, target, secret)

    # --- me ----------------------------------------------------------------------------

    async def me(self, ctx: RequestContext) -> "MeData":
        from app.modules.platform_admin.models import SupportSession
        from app.modules.tenants.models import Gym

        async with self.res.db.global_transaction() as s:
            user = await s.get_one(User, ctx.user_id)
            gym = await s.get(Gym, ctx.gym_id) if ctx.gym_id else None
            support = (
                await s.get(SupportSession, ctx.support_session_id)
                if ctx.support_session_id
                else None
            )
        async with self.res.db.user_transaction(ctx.user_id) as s:
            memberships = await tenants.list_memberships(s, ctx.user_id)
        return MeData(user, memberships, gym, support)

    # --- passwords ---------------------------------------------------------------------

    async def forgot_password(self, identifier: str, client: Client) -> OutgoingEmail | None:
        """Returns the email to send (caller schedules it after the response), or None. The API
        response is identical either way, so account existence isn't revealed."""
        await self.limiter.hit(rl.PASSWORD_FORGOT_IP, client.ip or "unknown")
        try:
            await self.limiter.hit(rl.PASSWORD_FORGOT_IDENTIFIER, rl.hash_identifier(identifier))
        except rl.RateLimitedError:
            return None  # silently drop: same response as success
        user = await self._find_user(identifier)
        if user is None or user.status != UserStatus.ACTIVE or not user.email:
            return None

        now = utcnow()
        secret = new_secret()
        async with self.res.db.global_transaction() as s:
            await s.execute(
                update(PasswordResetToken)
                .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
                .values(used_at=now)
            )
            s.add(
                PasswordResetToken(
                    user_id=user.id,
                    token_hash=digest(secret),
                    expires_at=now + timedelta(minutes=self.settings.password_reset_ttl_minutes),
                    requested_ip=client.ip,
                )
            )
            await audit.record(
                s, "auth.password.reset_requested", gym_id=None, actor_user_id=user.id, ip=client.ip
            )
        link = f"{self.settings.public_app_url}/reset-password#token={secret}"
        minutes = self.settings.password_reset_ttl_minutes
        return OutgoingEmail(
            to=user.email,
            subject="Reset your FitnessOS password",
            text=(
                f"Hi {user.full_name},\n\n"
                f"Use this link to choose a new password. It works once and expires in "
                f"{minutes} minutes:\n\n{link}\n\n"
                "If you didn't ask for this, ignore this email; your password stays the same.\n"
            ),
            html=email_tpl.layout(
                title="Reset your password",
                preheader=f"This link works once and expires in {minutes} minutes.",
                body=(
                    email_tpl.paragraph(f"Hi {user.full_name},")
                    + email_tpl.paragraph(
                        f"Use the button below to choose a new password. It works once and "
                        f"expires in {minutes} minutes."
                    )
                    + email_tpl.button("Choose a new password", link)
                ),
                footer=(
                    "If you didn't ask for this, ignore this email. Your password stays the same."
                ),
            ),
        )

    async def reset_password(self, token: str, password: str, client: Client) -> None:
        await self.limiter.hit(rl.PASSWORD_RESET_IP, client.ip or "unknown")
        now = utcnow()
        async with self.res.db.global_transaction() as s:
            row = await s.scalar(
                select(PasswordResetToken)
                .where(PasswordResetToken.token_hash == digest(token))
                .with_for_update()
            )
            if row is None or row.used_at is not None or row.expires_at <= now:
                raise InvalidTokenError(
                    "This reset link is invalid or has expired. Request a new one."
                )
            user = await s.get_one(User, row.user_id, with_for_update=True)
            if user.status != UserStatus.ACTIVE:
                raise InvalidTokenError("This reset link is invalid or has expired.")
            validate_new_password(password, user.email, user.phone, user.full_name)
            user.password_hash = await hash_password(password)
            user.password_changed_at = now
            user.email_verified_at = user.email_verified_at or now
            row.used_at = now
            revoked = await self._revoke_all_for_user(s, user.id, "password_reset")
            await audit.record(
                s, "auth.password.reset_completed", gym_id=None, actor_user_id=user.id, ip=client.ip
            )
        await self.cache.revoke_sessions(revoked)
        await self.cache.bump_user(user.id)

    async def change_password(self, ctx: RequestContext, current: str, new: str) -> None:
        async with self.res.db.global_transaction() as s:
            user = await s.get_one(User, ctx.user_id, with_for_update=True)
            if not await verify_password(user.password_hash, current):
                raise InvalidCredentialsError("Your current password is incorrect")
            validate_new_password(new, user.email, user.phone, user.full_name)
            user.password_hash = await hash_password(new)
            user.password_changed_at = utcnow()
            revoked = await self._revoke_all_for_user(
                s, user.id, "password_changed", keep=ctx.session_id
            )
        await self.cache.revoke_sessions(revoked)
        async with self._tx(ctx.gym_id) as s:
            await audit.record(
                s,
                "auth.password.changed",
                gym_id=ctx.gym_id,
                actor_user_id=ctx.user_id,
                changes={"other_sessions_revoked": len(revoked)},
                ip=ctx.ip,
            )
