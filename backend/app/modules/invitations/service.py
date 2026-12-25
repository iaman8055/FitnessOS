"""Invitations: a gym invites a person (by email) to become staff, trainer, member or co-owner.

Token format ``<gym_id>.<secret>``: the prefix picks the tenant to look in, the secret's SHA-256
must match a row there (RLS-scoped). Anti-escalation: an inviter can only grant a role whose
permissions are a subset of their own, and only owners can invite owners.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.integrations.email import templates as email_tpl
from app.integrations.email.base import OutgoingEmail
from app.modules.audit import service as audit
from app.modules.auth.models import TokenScope, User, UserStatus
from app.modules.auth.service import (
    AuthService,
    Client,
    InvalidCredentialsError,
    InvalidTokenError,
    Target,
    TokenBundle,
    validate_new_password,
)
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.staff.models import Role, RolePermission
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService, enforce_limit
from app.modules.subscriptions.overview import usage_query
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Gym, GymUser, GymUserKind, GymUserStatus
from app.security import rate_limit as rl
from app.security.context import AuthzCache, RequestContext
from app.security.passwords import hash_password, verify_password
from app.security.permissions import RoleTemplate, template_permissions
from app.security.tokens import digest, new_secret, split_scoped_token


@dataclass(frozen=True, slots=True)
class InvitationPreview:
    gym_name: str
    email: str
    full_name: str
    kind: str
    expires_at: object
    account_exists: bool


async def _role_permissions(session: AsyncSession, role: Role) -> frozenset[str]:
    if role.is_system and role.template_key:
        return template_permissions(role.template_key)
    keys = await session.scalars(
        select(RolePermission.permission_key).where(
            RolePermission.gym_id == role.gym_id, RolePermission.role_id == role.id
        )
    )
    return frozenset(keys)


class InvitationService:
    def __init__(self, res: Resources) -> None:
        self.res = res
        self.settings = res.settings

    def _email(self, gym: Gym, inv: Invitation, token: str) -> OutgoingEmail:
        link = f"{self.settings.public_app_url}/invite#token={token}"
        days = self.settings.invitation_ttl_days
        copy: dict[str, tuple[str, str, str]] = {
            GymUserKind.OWNER: (
                f"{gym.name} is set up on FitnessOS and you're its owner",
                "Set a password to open your gym dashboard: members, payments, staff, "
                "attendance and reports in one place.",
                "Set up my account",
            ),
            GymUserKind.STAFF: (
                f"You've been added to the {gym.name} team",
                "Set a password to start using the gym dashboard.",
                "Join the team",
            ),
            GymUserKind.TRAINER: (
                f"{gym.name} has added you as a trainer",
                "Set a password to see your members, sessions and workout plans.",
                "Join as trainer",
            ),
            GymUserKind.MEMBER: (
                f"Your {gym.name} member app is ready",
                "Set a password to see your membership, workouts, progress and payments. "
                "You can add it to your phone's home screen like an app.",
                "Open my member app",
            ),
        }
        what = copy.get(
            inv.kind,
            (
                f"You're invited to {gym.name}",
                "Set a password to get started.",
                "Accept invitation",
            ),
        )
        title, lead, cta = what
        rows = [
            email_tpl.Row("Gym", gym.name),
            email_tpl.Row("Your sign-in email", inv.email),
            email_tpl.Row("Link expires in", f"{days} days"),
        ]
        html = email_tpl.layout(
            title=title,
            preheader=f"{lead} The link expires in {days} days.",
            brand=gym.name,
            body=(
                email_tpl.paragraph(f"Hi {inv.full_name},")
                + email_tpl.paragraph(lead)
                + email_tpl.button(cta, link)
                + email_tpl.details(rows)
                + email_tpl.paragraph(
                    "If the button doesn't work, copy this link into your browser:"
                )
                + f'<p style="margin:0 0 14px;font-size:13px;word-break:break-all;color:#5f6663">'
                f"{escape(link)}</p>"
            ),
            footer="If you weren't expecting this invitation, you can ignore this email.",
        )
        text = (
            f"Hi {inv.full_name},\n\n{title}.\n{lead}\n\n"
            f"{cta}: {link}\n\n"
            f"Gym: {gym.name}\nYour sign-in email: {inv.email}\n"
            f"The link expires in {days} days.\n\n"
            "If you weren't expecting this invitation, you can ignore this email.\n"
        )
        return OutgoingEmail(
            to=inv.email,
            subject=f"{title}",
            text=text,
            html=html,
            from_name=f"{gym.name} via FitnessOS",
            reply_to=gym.contact_email or None,
        )

    async def create(
        self,
        ctx: RequestContext,
        *,
        email: str,
        full_name: str,
        kind: str,
        role_id: uuid.UUID | None,
    ) -> tuple[Invitation, OutgoingEmail]:
        gym_id = ctx.tenant_id
        if kind == GymUserKind.OWNER and ctx.kind != GymUserKind.OWNER:
            raise ForbiddenError("Only owners can invite another owner")
        if role_id is not None and kind != GymUserKind.STAFF:
            raise ValidationFailedError(
                "A custom role can only be chosen for staff invitations", field="role_id"
            )
        feature = F.MEMBERS_MAX if kind == GymUserKind.MEMBER else F.STAFF_MAX
        ents = await EntitlementService(self.res).get(gym_id)
        async with self.res.db.tenant_transaction(gym_id) as s:
            await enforce_limit(s, ents, feature, usage_query(gym_id, feature))
            if role_id is None:
                role = await tenants.system_role(
                    s, gym_id, tenants.DEFAULT_TEMPLATE_FOR_KIND[kind].value
                )
            else:
                role = await s.scalar(select(Role).where(Role.id == role_id, Role.gym_id == gym_id))
            if role is None:
                raise NotFoundError("Role not found")
            if role.template_key == RoleTemplate.OWNER and kind != GymUserKind.OWNER:
                raise ValidationFailedError(
                    "The owner role is only for owner invitations", field="role_id"
                )
            if not (await _role_permissions(s, role)) <= ctx.permissions:
                raise ForbiddenError("You can't grant a role with more access than your own")

            existing_member = await s.scalar(
                select(GymUser.id)
                .join(User, User.id == GymUser.user_id)
                .where(
                    GymUser.gym_id == gym_id,
                    User.email == email,
                    GymUser.status == GymUserStatus.ACTIVE,
                )
            )
            if existing_member:
                raise ConflictError("This person already belongs to the gym", code="DUPLICATE")
            gym = await s.get_one(Gym, gym_id)
            return await self.issue_in_session(
                s,
                gym,
                email=email,
                full_name=full_name,
                kind=kind,
                role=role,
                invited_by=ctx.user_id,
                ip=ctx.ip,
            )

    async def issue_in_session(
        self,
        s: AsyncSession,
        gym: Gym,
        *,
        email: str,
        full_name: str,
        kind: str,
        role: Role,
        invited_by: uuid.UUID | None,
        ip: str | None,
        phone: str | None = None,
    ) -> tuple[Invitation, OutgoingEmail]:
        """Insert an invitation inside the caller's tenant transaction (no permission checks:
        callers are platform onboarding or ``create``). Replaces any pending one for the email."""
        now = utcnow()
        pending = await s.scalar(
            select(Invitation).where(
                Invitation.gym_id == gym.id,
                Invitation.email == email,
                Invitation.status == InvitationStatus.PENDING,
            )
        )
        if pending is not None:
            pending.status, pending.revoked_at = InvitationStatus.REVOKED, now
            await s.flush()
        secret = new_secret()
        inv = Invitation(
            gym_id=gym.id,
            email=email,
            full_name=full_name,
            phone=phone,
            kind=kind,
            role_id=role.id,
            token_hash=digest(secret),
            expires_at=now + timedelta(days=self.settings.invitation_ttl_days),
            invited_by=invited_by,
        )
        s.add(inv)
        await s.flush()
        await audit.record(
            s,
            "invitation.created",
            gym_id=gym.id,
            actor_user_id=invited_by,
            entity_type="invitation",
            entity_id=inv.id,
            changes={"kind": kind, "role_id": str(role.id)},
            ip=ip,
        )
        return inv, self._email(gym, inv, f"{gym.id}.{secret}")

    async def list(
        self, ctx: RequestContext, *, page: int, page_size: int, status: str | None
    ) -> tuple[list[Invitation], int]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            q = select(Invitation).where(Invitation.gym_id == gym_id)
            if status:
                q = q.where(Invitation.status == status)
            total = await s.scalar(select(func.count()).select_from(q.subquery()))
            rows = await s.scalars(
                q.order_by(Invitation.created_at.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
            return list(rows), int(total or 0)

    async def revoke(self, ctx: RequestContext, invitation_id: uuid.UUID) -> Invitation:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            inv = await s.scalar(
                select(Invitation)
                .where(Invitation.id == invitation_id, Invitation.gym_id == gym_id)
                .with_for_update()
            )
            if inv is None:
                raise NotFoundError("Invitation not found")
            if inv.status != InvitationStatus.PENDING:
                raise ConflictError(
                    "Only pending invitations can be revoked", code="INVALID_STATE_TRANSITION"
                )
            inv.status, inv.revoked_at = InvitationStatus.REVOKED, utcnow()
            await audit.record(
                s,
                "invitation.revoked",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="invitation",
                entity_id=inv.id,
                ip=ctx.ip,
            )
        return inv

    # --- invitee side ------------------------------------------------------------------

    async def _load_pending(self, s: AsyncSession, gym_id: uuid.UUID, secret: str) -> Invitation:
        inv = await s.scalar(
            select(Invitation)
            .where(Invitation.gym_id == gym_id, Invitation.token_hash == digest(secret))
            .with_for_update()
        )
        if inv is None or inv.status != InvitationStatus.PENDING or inv.expires_at <= utcnow():
            raise InvalidTokenError(
                "This invitation is invalid, used or expired. Ask the gym for a new one."
            )
        return inv

    async def _link_member(
        self,
        s: AsyncSession,
        gym_id: uuid.UUID,
        inv: Invitation,
        user: User,
        gym_user_id: uuid.UUID,
    ) -> None:
        """Member app access belongs to a member record: link the invited one, or create one
        (invitations sent from the staff page carry no record)."""
        from app.core.dates import local_today
        from app.modules.members.models import Member
        from app.modules.payments.sequences import next_value

        member = None
        if inv.member_id is not None:
            member = await s.scalar(
                select(Member).where(
                    Member.id == inv.member_id, Member.gym_id == gym_id, Member.deleted_at.is_(None)
                )
            )
        if member is None:
            gym = await s.get_one(Gym, gym_id)
            first, _, last = user.full_name.partition(" ")
            member = Member(
                gym_id=gym_id,
                member_code=f"M{await next_value(s, gym_id, 'member'):05d}",
                first_name=first or user.full_name,
                last_name=last or None,
                email=user.email,
                phone=user.phone,
                joined_on=local_today(gym.timezone),
                created_by=inv.invited_by,
            )
            s.add(member)
        member.gym_user_id = gym_user_id
        await s.flush()

    async def preview(self, token: str, client: Client) -> InvitationPreview:
        await rl.RateLimiter(self.res.redis).hit(rl.INVITATION_ACCEPT_IP, client.ip or "unknown")
        parsed = split_scoped_token(token)
        if parsed is None:
            raise InvalidTokenError("This invitation link is invalid.")
        gym_id, secret = parsed
        async with self.res.db.tenant_transaction(gym_id) as s:
            inv = await self._load_pending(s, gym_id, secret)
            gym = await s.get_one(Gym, gym_id)
            exists = await s.scalar(select(User.id).where(User.email == inv.email)) is not None
            return InvitationPreview(
                gym_name=gym.name,
                email=inv.email,
                full_name=inv.full_name,
                kind=inv.kind,
                expires_at=inv.expires_at,
                account_exists=exists,
            )

    async def accept(
        self, token: str, *, password: str, full_name: str | None, client: Client
    ) -> TokenBundle:
        """New account: sets name + password. Existing account: proves ownership with its
        current password. Either way the invitee ends up signed in to the gym."""
        await rl.RateLimiter(self.res.redis).hit(rl.INVITATION_ACCEPT_IP, client.ip or "unknown")
        parsed = split_scoped_token(token)
        if parsed is None:
            raise InvalidTokenError("This invitation link is invalid.")
        gym_id, secret = parsed
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            inv = await self._load_pending(s, gym_id, secret)
            user = await s.scalar(select(User).where(User.email == inv.email).with_for_update())
            if user is not None:
                if user.status != UserStatus.ACTIVE:
                    raise ForbiddenError("This account is disabled", code="ACCOUNT_DISABLED")
                if user.password_hash is None:
                    validate_new_password(password, user.email, user.full_name)
                    user.password_hash = await hash_password(password)
                    user.password_changed_at = now
                elif not await verify_password(user.password_hash, password):
                    raise InvalidCredentialsError(
                        "You already have a FitnessOS account. Enter its password to accept."
                    )
                user.email_verified_at = user.email_verified_at or now
            else:
                name = (full_name or inv.full_name).strip()
                validate_new_password(password, inv.email, name)
                # The phone given at invitation (e.g. the owner's at registration), unless another
                # account already uses it (phones are unique sign-in identifiers).
                phone = inv.phone
                if phone and await s.scalar(select(User.id).where(User.phone == phone)):
                    phone = None
                user = User(
                    email=inv.email,
                    full_name=name,
                    phone=phone,
                    password_hash=await hash_password(password),
                    password_changed_at=now,
                    email_verified_at=now,
                )
                s.add(user)
                await s.flush()

            gym_user = await tenants.add_gym_user(
                s,
                gym_id=gym_id,
                user_id=user.id,
                kind=inv.kind,
                role_id=inv.role_id,
                created_by=inv.invited_by,
            )
            if inv.kind == GymUserKind.MEMBER:
                await self._link_member(s, gym_id, inv, user, gym_user.id)
            inv.status, inv.accepted_at, inv.accepted_user_id = (
                InvitationStatus.ACCEPTED,
                now,
                user.id,
            )
            await audit.record(
                s,
                "invitation.accepted",
                gym_id=gym_id,
                actor_user_id=user.id,
                entity_type="invitation",
                entity_id=inv.id,
                changes={"gym_user_id": str(gym_user.id), "kind": inv.kind},
                ip=client.ip,
            )
        await AuthzCache(self.res).bump_user(user.id)
        target = Target(TokenScope.TENANT, gym_id, gym_user.id, gym_user.kind)
        return await AuthService(self.res).start_session(user, target, client)
