"""Devices, agents, enrolments, unmapped punches, attendance lists, manual check-in and the
member's own history. Device/agent ingestion lives at the bottom (``IngestService``)."""

import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthenticatedError,
    ValidationFailedError,
)
from app.core.resources import Resources
from app.integrations.biometric.base import Punch
from app.modules.analytics.rollup import mark_dirty
from app.modules.attendance.ingest import (
    new_agent_token,
    resolve_credential,
    schedule_processing,
    serial_key,
    store_punches,
    token_key,
)
from app.modules.attendance.models import (
    AttendanceRecord,
    BiometricDevice,
    BiometricEnrollment,
    DeviceSyncLog,
    IntegrationAgent,
    IntegrationCredential,
    RawAttendanceEvent,
)
from app.modules.attendance.processing import process_gym, requeue_unmapped
from app.modules.attendance.schemas import (
    AgentCreate,
    AgentEventsBody,
    AgentHeartbeatBody,
    AgentUpdate,
    CheckInBody,
    DeviceCreate,
    DeviceUpdate,
    EnrollmentCreate,
    ResolveUnmappedBody,
)
from app.modules.audit import service as audit
from app.modules.members.models import Member
from app.modules.members.service import current_term
from app.modules.memberships.models import MemberSubscription, SubscriptionState
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.tenants.models import Branch, Gym, GymStatus
from app.modules.tenants.settings import _timezones, load_settings
from app.security import rate_limit as rl
from app.security.context import RequestContext

ONLINE_WINDOW = timedelta(minutes=10)
LATEST_AGENT_VERSION = "1.0.0"
OCCUPANCY_NOTE = (
    "Counts are check-ins. Devices that record entry only can't tell who has left, "
    "so this is not live occupancy."
)
AGENT_LIMIT = rl.Limit("agent_ingest", 240, 60)
ADMS_LIMIT = rl.Limit("adms_ingest", 240, 60)
OK_MEMBERSHIP = {SubscriptionState.ACTIVE, SubscriptionState.GRACE}


def _health(status: str, last_seen: datetime | None) -> str:
    if status == "disabled":
        return "disabled"
    if last_seen is None:
        return "never_seen"
    return "online" if utcnow() - last_seen <= ONLINE_WINDOW else "stale"


def _check_tz(value: str | None) -> None:
    if value and value not in _timezones():
        raise ValidationFailedError(
            "Unknown time zone. Use an IANA name such as Asia/Kolkata.", field="timezone"
        )


def _in_scope(ctx: RequestContext, branch_id: uuid.UUID) -> bool:
    return ctx.branch_scope is None or branch_id in ctx.branch_scope


class AttendanceService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- helpers ---------------------------------------------------------------------------

    async def _branch(self, s: AsyncSession, ctx: RequestContext, branch_id: uuid.UUID) -> Branch:
        branch: Branch | None = await s.scalar(
            select(Branch).where(Branch.id == branch_id, Branch.gym_id == ctx.tenant_id)
        )
        if branch is None or not _in_scope(ctx, branch.id):
            raise NotFoundError("Branch not found")
        return branch

    async def _device(
        self, s: AsyncSession, ctx: RequestContext, device_id: uuid.UUID, lock: bool = False
    ) -> BiometricDevice:
        q = select(BiometricDevice).where(
            BiometricDevice.id == device_id, BiometricDevice.gym_id == ctx.tenant_id
        )
        device: BiometricDevice | None = await s.scalar(q.with_for_update() if lock else q)
        if device is None or not _in_scope(ctx, device.branch_id):
            raise NotFoundError("Device not found")
        return device

    async def _agent(
        self, s: AsyncSession, ctx: RequestContext, agent_id: uuid.UUID
    ) -> IntegrationAgent:
        agent: IntegrationAgent | None = await s.scalar(
            select(IntegrationAgent).where(
                IntegrationAgent.id == agent_id, IntegrationAgent.gym_id == ctx.tenant_id
            )
        )
        if agent is None or not _in_scope(ctx, agent.branch_id):
            raise NotFoundError("Agent not found")
        return agent

    async def _member(self, s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID) -> Member:
        q = select(Member).where(
            Member.id == member_id, Member.gym_id == ctx.tenant_id, Member.deleted_at.is_(None)
        )
        if ctx.branch_scope is not None:
            q = q.where(
                or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope))
            )
        member: Member | None = await s.scalar(q)
        if member is None:
            raise NotFoundError("Member not found")
        return member

    @staticmethod
    async def _branch_names(s: AsyncSession, gym_id: uuid.UUID) -> dict[uuid.UUID, str]:
        return dict(
            (await s.execute(select(Branch.id, Branch.name).where(Branch.gym_id == gym_id)))
            .tuples()
            .all()
        )

    # --- devices ---------------------------------------------------------------------------

    async def list_devices(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = select(BiometricDevice).where(BiometricDevice.gym_id == ctx.tenant_id)
            if ctx.branch_scope is not None:
                q = q.where(BiometricDevice.branch_id.in_(ctx.branch_scope))
            devices = list(await s.scalars(q.order_by(BiometricDevice.name)))
            return await self._devices_out(s, ctx.tenant_id, devices)

    async def _devices_out(
        self, s: AsyncSession, gym_id: uuid.UUID, devices: list[BiometricDevice]
    ) -> list[dict[str, Any]]:
        if not devices:
            return []
        ids = [d.id for d in devices]
        branches = await self._branch_names(s, gym_id)
        agents = dict(
            (
                await s.execute(
                    select(IntegrationAgent.id, IntegrationAgent.name).where(
                        IntegrationAgent.gym_id == gym_id
                    )
                )
            )
            .tuples()
            .all()
        )
        enrolled = dict(
            (
                await s.execute(
                    select(BiometricEnrollment.device_id, func.count())
                    .where(
                        BiometricEnrollment.gym_id == gym_id, BiometricEnrollment.device_id.in_(ids)
                    )
                    .group_by(BiometricEnrollment.device_id)
                )
            )
            .tuples()
            .all()
        )
        unmapped = dict(
            (
                await s.execute(
                    select(
                        RawAttendanceEvent.device_id,
                        func.count(func.distinct(RawAttendanceEvent.device_user_ref)),
                    )
                    .where(
                        RawAttendanceEvent.gym_id == gym_id,
                        RawAttendanceEvent.device_id.in_(ids),
                        RawAttendanceEvent.processing_status == "unmapped",
                    )
                    .group_by(RawAttendanceEvent.device_id)
                )
            )
            .tuples()
            .all()
        )
        return [
            {
                "id": d.id,
                "branch_id": d.branch_id,
                "branch_name": branches.get(d.branch_id, ""),
                "name": d.name,
                "connection_method": d.connection_method,
                "agent_id": d.agent_id,
                "agent_name": agents.get(d.agent_id) if d.agent_id else None,
                "manufacturer": d.manufacturer,
                "model": d.model,
                "firmware": d.firmware,
                "serial_no": d.serial_no,
                "direction_mode": d.direction_mode,
                "timezone": d.timezone,
                "ip_allowlist": list(d.ip_allowlist),
                "status": d.status,
                "health": _health(d.status, d.last_seen_at),
                "last_seen_at": d.last_seen_at,
                "last_sync_at": d.last_sync_at,
                "last_error": d.last_error,
                "enrollments": enrolled.get(d.id, 0),
                "unmapped_refs": unmapped.get(d.id, 0),
            }
            for d in devices
        ]

    async def create_device(self, ctx: RequestContext, body: DeviceCreate) -> dict[str, Any]:
        _check_tz(body.timezone)
        if body.connection_method == "adms_push" and not body.serial_no:
            raise ValidationFailedError("Enter the device's serial number", field="serial_no")
        if body.connection_method == "agent" and body.agent_id is None:
            raise ValidationFailedError(
                "Choose the agent this device is connected to", field="agent_id"
            )
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await self._branch(s, ctx, body.branch_id)
            if body.agent_id:
                agent = await self._agent(s, ctx, body.agent_id)
                if agent.branch_id != body.branch_id:
                    raise ValidationFailedError(
                        "The agent belongs to another branch", field="agent_id"
                    )
            device = BiometricDevice(
                gym_id=ctx.tenant_id,
                branch_id=body.branch_id,
                name=body.name,
                connection_method=body.connection_method,
                agent_id=body.agent_id if body.connection_method == "agent" else None,
                manufacturer=body.manufacturer,
                model=body.model,
                firmware=body.firmware,
                serial_no=body.serial_no,
                direction_mode=body.direction_mode,
                timezone=body.timezone,
                ip_allowlist=body.ip_allowlist,
                status="active",
            )
            s.add(device)
            await s.flush()
            if device.connection_method == "adms_push" and device.serial_no:
                taken = await s.scalar(
                    select(func.count()).where(
                        IntegrationCredential.lookup_key == serial_key(device.serial_no),
                        IntegrationCredential.revoked_at.is_(None),
                    )
                )
                if taken:
                    raise ConflictError(
                        "A device with this serial number is already registered",
                        code="SERIAL_TAKEN",
                    )
                s.add(
                    IntegrationCredential(
                        gym_id=ctx.tenant_id,
                        kind="adms_serial",
                        subject_id=device.id,
                        lookup_key=serial_key(device.serial_no),
                        hint=device.serial_no[-6:],
                    )
                )
            await audit.record(
                s,
                "device.registered",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="biometric_device",
                entity_id=device.id,
                changes={"name": device.name, "method": device.connection_method},
                ip=ctx.ip,
            )
            return (await self._devices_out(s, ctx.tenant_id, [device]))[0]

    async def update_device(
        self, ctx: RequestContext, device_id: uuid.UUID, body: DeviceUpdate
    ) -> dict[str, Any]:
        _check_tz(body.timezone)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            device = await self._device(s, ctx, device_id, lock=True)
            data = body.model_dump(exclude_unset=True)
            if "branch_id" in data and data["branch_id"] is not None:
                await self._branch(s, ctx, data["branch_id"])
                if device.agent_id:
                    agent = await self._agent(s, ctx, device.agent_id)
                    if agent.branch_id != data["branch_id"]:
                        raise ValidationFailedError(
                            "Move the agent first; it serves another branch", field="branch_id"
                        )
            for k, v in data.items():
                if v is not None or k == "timezone":
                    setattr(device, k, v)
            if device.connection_method == "adms_push" and "status" in data:
                await s.execute(
                    update(IntegrationCredential)
                    .where(
                        IntegrationCredential.subject_id == device.id,
                        IntegrationCredential.kind == "adms_serial",
                    )
                    .values(revoked_at=utcnow() if device.status == "disabled" else None)
                )
            await audit.record(
                s,
                "device.updated",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="biometric_device",
                entity_id=device.id,
                changes={k: str(v) for k, v in data.items()},
                ip=ctx.ip,
            )
            return (await self._devices_out(s, ctx.tenant_id, [device]))[0]

    async def sync_logs(
        self, ctx: RequestContext, device_id: uuid.UUID | None, agent_id: uuid.UUID | None
    ) -> list[DeviceSyncLog]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = select(DeviceSyncLog).where(DeviceSyncLog.gym_id == ctx.tenant_id)
            if device_id:
                await self._device(s, ctx, device_id)
                q = q.where(DeviceSyncLog.device_id == device_id)
            if agent_id:
                await self._agent(s, ctx, agent_id)
                q = q.where(DeviceSyncLog.agent_id == agent_id)
            return list(await s.scalars(q.order_by(DeviceSyncLog.started_at.desc()).limit(100)))

    # --- agents ----------------------------------------------------------------------------

    async def list_agents(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = select(IntegrationAgent).where(IntegrationAgent.gym_id == ctx.tenant_id)
            if ctx.branch_scope is not None:
                q = q.where(IntegrationAgent.branch_id.in_(ctx.branch_scope))
            return await self._agents_out(
                s, ctx.tenant_id, list(await s.scalars(q.order_by(IntegrationAgent.name)))
            )

    async def _agents_out(
        self, s: AsyncSession, gym_id: uuid.UUID, agents: list[IntegrationAgent]
    ) -> list[dict[str, Any]]:
        if not agents:
            return []
        ids = [a.id for a in agents]
        branches = await self._branch_names(s, gym_id)
        hints = dict(
            (
                await s.execute(
                    select(IntegrationCredential.subject_id, IntegrationCredential.hint).where(
                        IntegrationCredential.subject_id.in_(ids),
                        IntegrationCredential.kind == "agent",
                        IntegrationCredential.revoked_at.is_(None),
                    )
                )
            )
            .tuples()
            .all()
        )
        counts = dict(
            (
                await s.execute(
                    select(BiometricDevice.agent_id, func.count())
                    .where(BiometricDevice.gym_id == gym_id, BiometricDevice.agent_id.in_(ids))
                    .group_by(BiometricDevice.agent_id)
                )
            )
            .tuples()
            .all()
        )
        return [
            {
                "id": a.id,
                "branch_id": a.branch_id,
                "branch_name": branches.get(a.branch_id, ""),
                "name": a.name,
                "status": a.status,
                "health": _health(a.status, a.last_heartbeat_at),
                "version": a.version,
                "hostname": a.hostname,
                "last_heartbeat_at": a.last_heartbeat_at,
                "last_error": a.last_error,
                "credential_hint": hints.get(a.id),
                "devices": counts.get(a.id, 0),
            }
            for a in agents
        ]

    async def _issue_token(
        self, s: AsyncSession, ctx: RequestContext, agent: IntegrationAgent
    ) -> str:
        await s.execute(
            update(IntegrationCredential)
            .where(
                IntegrationCredential.subject_id == agent.id,
                IntegrationCredential.kind == "agent",
                IntegrationCredential.revoked_at.is_(None),
            )
            .values(revoked_at=utcnow())
        )
        token = new_agent_token()
        s.add(
            IntegrationCredential(
                gym_id=ctx.tenant_id,
                kind="agent",
                subject_id=agent.id,
                lookup_key=token_key(token),
                hint=token[-4:],
            )
        )
        await audit.record(
            s,
            "agent.credential_issued",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="integration_agent",
            entity_id=agent.id,
            ip=ctx.ip,
        )
        return token

    async def create_agent(
        self, ctx: RequestContext, body: AgentCreate
    ) -> tuple[dict[str, Any], str]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await self._branch(s, ctx, body.branch_id)
            agent = IntegrationAgent(
                gym_id=ctx.tenant_id, branch_id=body.branch_id, name=body.name, status="active"
            )
            s.add(agent)
            await s.flush()
            token = await self._issue_token(s, ctx, agent)
            await s.flush()
            return (await self._agents_out(s, ctx.tenant_id, [agent]))[0], token

    async def rotate_agent(
        self, ctx: RequestContext, agent_id: uuid.UUID
    ) -> tuple[dict[str, Any], str]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            agent = await self._agent(s, ctx, agent_id)
            token = await self._issue_token(s, ctx, agent)
            await s.flush()
            return (await self._agents_out(s, ctx.tenant_id, [agent]))[0], token

    async def update_agent(
        self, ctx: RequestContext, agent_id: uuid.UUID, body: AgentUpdate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            agent = await self._agent(s, ctx, agent_id)
            if body.name:
                agent.name = body.name
            if body.status:
                agent.status = body.status
                if body.status == "disabled":
                    await s.execute(
                        update(IntegrationCredential)
                        .where(
                            IntegrationCredential.subject_id == agent.id,
                            IntegrationCredential.kind == "agent",
                            IntegrationCredential.revoked_at.is_(None),
                        )
                        .values(revoked_at=utcnow())
                    )
            await audit.record(
                s,
                "agent.updated",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="integration_agent",
                entity_id=agent.id,
                changes=body.model_dump(exclude_none=True),
                ip=ctx.ip,
            )
            return (await self._agents_out(s, ctx.tenant_id, [agent]))[0]

    # --- enrolments ------------------------------------------------------------------------

    async def list_enrollments(
        self, ctx: RequestContext, device_id: uuid.UUID | None, member_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = (
                select(BiometricEnrollment, Member, BiometricDevice.name)
                .join(
                    Member,
                    and_(
                        Member.id == BiometricEnrollment.member_id,
                        Member.gym_id == BiometricEnrollment.gym_id,
                    ),
                )
                .outerjoin(
                    BiometricDevice,
                    and_(
                        BiometricDevice.id == BiometricEnrollment.device_id,
                        BiometricDevice.gym_id == BiometricEnrollment.gym_id,
                    ),
                )
                .where(BiometricEnrollment.gym_id == ctx.tenant_id)
            )
            if device_id:
                q = q.where(BiometricEnrollment.device_id == device_id)
            if member_id:
                q = q.where(BiometricEnrollment.member_id == member_id)
            rows = (
                await s.execute(q.order_by(BiometricEnrollment.device_user_ref).limit(1000))
            ).all()
            return [self._enrollment_out(e, m, dn) for e, m, dn in rows]

    @staticmethod
    def _enrollment_out(
        e: BiometricEnrollment, m: Member, device_name: str | None
    ) -> dict[str, Any]:
        return {
            "id": e.id,
            "member_id": m.id,
            "member_name": f"{m.first_name} {m.last_name or ''}".strip(),
            "member_code": m.member_code,
            "device_id": e.device_id,
            "device_name": device_name,
            "device_user_ref": e.device_user_ref,
            "consent_recorded_at": e.consent_recorded_at,
            "created_at": e.created_at,
        }

    async def _enroll(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        member_id: uuid.UUID,
        device_id: uuid.UUID | None,
        ref: str,
        consent: bool,
    ) -> tuple[BiometricEnrollment, Member, str | None]:
        if not consent:
            raise ValidationFailedError(
                "Confirm the member agreed to biometric enrolment on the device",
                field="consent_confirmed",
            )
        member = await self._member(s, ctx, member_id)
        device_name = None
        if device_id:
            device_name = (await self._device(s, ctx, device_id)).name
        ref = ref.strip()
        existing = await s.scalar(
            select(BiometricEnrollment).where(
                BiometricEnrollment.gym_id == ctx.tenant_id,
                BiometricEnrollment.device_user_ref == ref,
                BiometricEnrollment.device_id.is_(None)
                if device_id is None
                else BiometricEnrollment.device_id == device_id,
            )
        )
        if existing is not None:
            raise ConflictError(
                f"User number {ref} is already linked to a member", code="ENROLLMENT_EXISTS"
            )
        enrollment = BiometricEnrollment(
            gym_id=ctx.tenant_id,
            device_id=device_id,
            device_user_ref=ref,
            member_id=member.id,
            consent_recorded_at=utcnow(),
            created_by=ctx.user_id,
        )
        s.add(enrollment)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise ConflictError(
                f"User number {ref} is already linked to a member", code="ENROLLMENT_EXISTS"
            ) from exc
        await audit.record(
            s,
            "biometric.enrolled",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="member",
            entity_id=member.id,
            changes={
                "device_id": str(device_id) if device_id else None,
                "ref": ref,
                "consent": True,
            },
            ip=ctx.ip,
        )
        return enrollment, member, device_name

    async def create_enrollment(
        self, ctx: RequestContext, body: EnrollmentCreate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e, m, dn = await self._enroll(
                s, ctx, body.member_id, body.device_id, body.device_user_ref, body.consent_confirmed
            )
            requeued = await requeue_unmapped(s, ctx.tenant_id, body.device_id, e.device_user_ref)
            out = self._enrollment_out(e, m, dn)
        if requeued:
            await process_gym(self.res, ctx.tenant_id)
        return out

    async def delete_enrollment(self, ctx: RequestContext, enrollment_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e = await s.scalar(
                select(BiometricEnrollment).where(
                    BiometricEnrollment.id == enrollment_id,
                    BiometricEnrollment.gym_id == ctx.tenant_id,
                )
            )
            if e is None:
                raise NotFoundError("Enrolment not found")
            await audit.record(
                s,
                "biometric.unenrolled",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=e.member_id,
                changes={"ref": e.device_user_ref},
                ip=ctx.ip,
            )
            await s.delete(e)

    # --- unmapped --------------------------------------------------------------------------

    async def unmapped(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            branches = await self._branch_names(s, ctx.tenant_id)
            q = (
                select(
                    RawAttendanceEvent.device_id,
                    RawAttendanceEvent.device_user_ref,
                    func.count(),
                    func.min(RawAttendanceEvent.punched_at),
                    func.max(RawAttendanceEvent.punched_at),
                    BiometricDevice.name,
                    BiometricDevice.branch_id,
                )
                .join(
                    BiometricDevice,
                    and_(
                        BiometricDevice.id == RawAttendanceEvent.device_id,
                        BiometricDevice.gym_id == RawAttendanceEvent.gym_id,
                    ),
                )
                .where(
                    RawAttendanceEvent.gym_id == ctx.tenant_id,
                    RawAttendanceEvent.processing_status == "unmapped",
                )
                .group_by(
                    RawAttendanceEvent.device_id,
                    RawAttendanceEvent.device_user_ref,
                    BiometricDevice.name,
                    BiometricDevice.branch_id,
                )
                .order_by(func.max(RawAttendanceEvent.punched_at).desc())
                .limit(500)
            )
            if ctx.branch_scope is not None:
                q = q.where(BiometricDevice.branch_id.in_(ctx.branch_scope))
            return [
                {
                    "device_id": d,
                    "device_user_ref": ref,
                    "events": n,
                    "first_seen": first,
                    "last_seen": last,
                    "device_name": name,
                    "branch_name": branches.get(branch, ""),
                }
                for d, ref, n, first, last, name, branch in (await s.execute(q)).tuples().all()
            ]

    async def resolve_unmapped(
        self, ctx: RequestContext, body: ResolveUnmappedBody
    ) -> dict[str, int]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await self._device(s, ctx, body.device_id)
            if body.action == "ignore":
                result = await s.execute(
                    update(RawAttendanceEvent)
                    .where(
                        RawAttendanceEvent.gym_id == ctx.tenant_id,
                        RawAttendanceEvent.device_id == body.device_id,
                        RawAttendanceEvent.device_user_ref == body.device_user_ref,
                        RawAttendanceEvent.processing_status == "unmapped",
                    )
                    .values(
                        processing_status="ignored", processed_at=utcnow(), note="Ignored by staff"
                    )
                )
                await audit.record(
                    s,
                    "attendance.unmapped_ignored",
                    gym_id=ctx.tenant_id,
                    actor_user_id=ctx.user_id,
                    entity_type="biometric_device",
                    entity_id=body.device_id,
                    changes={"ref": body.device_user_ref},
                    ip=ctx.ip,
                )
                return {"events": int(result.rowcount or 0), "attendance_created": 0}  # type: ignore[attr-defined]
            if body.member_id is None:
                raise ValidationFailedError("Choose the member", field="member_id")
            device_id = body.device_id if body.scope == "device" else None
            await self._enroll(
                s, ctx, body.member_id, device_id, body.device_user_ref, body.consent_confirmed
            )
            requeued = await requeue_unmapped(s, ctx.tenant_id, device_id, body.device_user_ref)
        summary = await process_gym(self.res, ctx.tenant_id)
        return {"events": requeued, "attendance_created": int(summary["processed"])}

    # --- attendance ------------------------------------------------------------------------

    async def _records_out(
        self, s: AsyncSession, gym_id: uuid.UUID, rows: list[AttendanceRecord]
    ) -> list[dict[str, Any]]:
        if not rows:
            return []
        member_ids = {r.member_id for r in rows}
        members = {
            m.id: m
            for m in await s.scalars(
                select(Member).where(Member.gym_id == gym_id, Member.id.in_(member_ids))
            )
        }
        subs: dict[uuid.UUID, list[MemberSubscription]] = {}
        for sub in await s.scalars(
            select(MemberSubscription).where(
                MemberSubscription.gym_id == gym_id, MemberSubscription.member_id.in_(member_ids)
            )
        ):
            subs.setdefault(sub.member_id, []).append(sub)
        branches = await self._branch_names(s, gym_id)
        device_ids = {r.device_id for r in rows if r.device_id}
        devices = (
            dict(
                (
                    await s.execute(
                        select(BiometricDevice.id, BiometricDevice.name).where(
                            BiometricDevice.id.in_(device_ids)
                        )
                    )
                )
                .tuples()
                .all()
            )
            if device_ids
            else {}
        )
        out = []
        for r in rows:
            m = members[r.member_id]
            term = current_term(subs.get(r.member_id, []))
            out.append(
                {
                    "id": r.id,
                    "member_id": m.id,
                    "member_name": f"{m.first_name} {m.last_name or ''}".strip(),
                    "member_code": m.member_code,
                    "branch_id": r.branch_id,
                    "branch_name": branches.get(r.branch_id, ""),
                    "check_in_at": r.check_in_at,
                    "check_out_at": r.check_out_at,
                    "local_date": r.local_date,
                    "source": r.source,
                    "device_name": devices.get(r.device_id) if r.device_id else None,
                    "punches": len(r.source_event_ids),
                    "membership_status": term.status if term else None,
                    "note": r.note,
                    "voided_at": r.voided_at,
                    "void_reason": r.void_reason,
                }
            )
        return out

    def _records_query(self, ctx: RequestContext) -> Select[Any]:
        q = select(AttendanceRecord).where(AttendanceRecord.gym_id == ctx.tenant_id)
        if ctx.branch_scope is not None:
            q = q.where(AttendanceRecord.branch_id.in_(ctx.branch_scope))
        return q

    async def list_records(
        self,
        ctx: RequestContext,
        *,
        date_from: date | None,
        date_to: date | None,
        branch_id: uuid.UUID | None,
        member_id: uuid.UUID | None,
        source: str | None,
        include_voided: bool,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            today = local_today(gym.timezone)
            date_from = date_from or today
            date_to = date_to or date_from
            if date_to < date_from or (date_to - date_from).days > 92:
                raise ValidationFailedError("Choose a range of up to 3 months", field="date_to")
            q = self._records_query(ctx).where(
                AttendanceRecord.local_date >= date_from, AttendanceRecord.local_date <= date_to
            )
            if branch_id:
                q = q.where(AttendanceRecord.branch_id == branch_id)
            if member_id:
                q = q.where(AttendanceRecord.member_id == member_id)
            if source:
                q = q.where(AttendanceRecord.source == source)
            if not include_voided:
                q = q.where(AttendanceRecord.voided_at.is_(None))
            total = int(await s.scalar(select(func.count()).select_from(q.subquery())) or 0)
            rows = list(
                await s.scalars(
                    q.order_by(AttendanceRecord.check_in_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            return {
                "items": await self._records_out(s, ctx.tenant_id, rows),
                "total": total,
                "page": page,
                "page_size": page_size,
            }

    async def today(self, ctx: RequestContext) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            day = local_today(gym.timezone)
            base = (
                self._records_query(ctx)
                .where(AttendanceRecord.local_date == day, AttendanceRecord.voided_at.is_(None))
                .subquery()
            )
            check_ins = int(await s.scalar(select(func.count()).select_from(base)) or 0)
            unique = int(await s.scalar(select(func.count(func.distinct(base.c.member_id)))) or 0)
            last_hour = int(
                await s.scalar(
                    select(func.count())
                    .select_from(base)
                    .where(base.c.check_in_at >= utcnow() - timedelta(hours=1))
                )
                or 0
            )
            branches = await self._branch_names(s, ctx.tenant_id)
            by_branch = [
                {"branch_id": b, "branch_name": branches.get(b, ""), "check_ins": n}
                for b, n in (
                    await s.execute(
                        select(base.c.branch_id, func.count()).group_by(base.c.branch_id)
                    )
                )
                .tuples()
                .all()
            ]
            unmapped = int(
                await s.scalar(
                    select(func.count()).select_from(
                        select(RawAttendanceEvent.device_id, RawAttendanceEvent.device_user_ref)
                        .where(
                            RawAttendanceEvent.gym_id == ctx.tenant_id,
                            RawAttendanceEvent.processing_status == "unmapped",
                        )
                        .distinct()
                        .subquery()
                    )
                )
                or 0
            )
            offline = int(
                await s.scalar(
                    select(func.count()).where(
                        BiometricDevice.gym_id == ctx.tenant_id,
                        BiometricDevice.status == "active",
                        or_(
                            BiometricDevice.last_seen_at.is_(None),
                            BiometricDevice.last_seen_at < utcnow() - ONLINE_WINDOW,
                        ),
                    )
                )
                or 0
            )
            return {
                "date": day,
                "check_ins": check_ins,
                "unique_members": unique,
                "last_hour": last_hour,
                "by_branch": by_branch,
                "unmapped_refs": unmapped,
                "devices_offline": offline,
                "occupancy_note": OCCUPANCY_NOTE,
            }

    async def check_in(self, ctx: RequestContext, body: CheckInBody) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            tz = ZoneInfo(gym.timezone)
            member = await self._member(s, ctx, body.member_id)
            branch_id = body.branch_id or member.home_branch_id
            if branch_id is None:
                raise ValidationFailedError("Choose the branch", field="branch_id")
            await self._branch(s, ctx, branch_id)
            now = utcnow()
            at = body.at or now
            if at.tzinfo is None:
                at = at.replace(tzinfo=tz)
            if at > now + timedelta(minutes=5) or at < now - timedelta(days=7):
                raise ValidationFailedError("Choose a time within the last 7 days", field="at")
            window = timedelta(
                minutes=load_settings(gym.settings).attendance_duplicate_window_minutes
            )
            near = await s.scalar(
                select(AttendanceRecord).where(
                    AttendanceRecord.gym_id == ctx.tenant_id,
                    AttendanceRecord.member_id == member.id,
                    AttendanceRecord.voided_at.is_(None),
                    AttendanceRecord.check_in_at >= at - window,
                    AttendanceRecord.check_in_at <= at + window,
                )
            )
            if near is not None:
                raise ConflictError(
                    f"Already checked in at {near.check_in_at.astimezone(tz):%H:%M}",
                    code="ALREADY_CHECKED_IN",
                )
            record = AttendanceRecord(
                gym_id=ctx.tenant_id,
                branch_id=branch_id,
                member_id=member.id,
                check_in_at=at,
                local_date=at.astimezone(tz).date(),
                source="manual",
                recorded_by=ctx.user_id,
                note=body.note,
            )
            s.add(record)
            await s.flush()
            await audit.record(
                s,
                "attendance.manual_check_in",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=member.id,
                changes={"record_id": str(record.id)},
                ip=ctx.ip,
            )
            out = (await self._records_out(s, ctx.tenant_id, [record]))[0]
            status = out["membership_status"]
            warning = None
            if status is None:
                warning = "This member has no membership."
            elif status not in OK_MEMBERSHIP:
                warning = f"Membership is {status}."
            elif status == SubscriptionState.GRACE:
                warning = "Membership has ended and is in its grace period."
        await mark_dirty(self.res.redis, ctx.tenant_id, [record.local_date])
        return {"record": out, "warning": warning}

    async def void(self, ctx: RequestContext, record_id: uuid.UUID, reason: str) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            record = await s.scalar(
                self._records_query(ctx).where(AttendanceRecord.id == record_id).with_for_update()
            )
            if record is None:
                raise NotFoundError("Check-in not found")
            if record.voided_at is not None:
                raise ConflictError("This check-in is already voided", code="ALREADY_VOIDED")
            record.voided_at, record.voided_by, record.void_reason = utcnow(), ctx.user_id, reason
            await audit.record(
                s,
                "attendance.voided",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=record.member_id,
                changes={"record_id": str(record.id), "reason": reason},
                ip=ctx.ip,
            )
            out = (await self._records_out(s, ctx.tenant_id, [record]))[0]
        await mark_dirty(self.res.redis, ctx.tenant_id, [record.local_date])
        return out

    async def mine(self, ctx: RequestContext) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member: Member | None = await s.scalar(
                select(Member).where(
                    Member.gym_id == ctx.tenant_id,
                    Member.gym_user_id == ctx.gym_user_id,
                    Member.deleted_at.is_(None),
                )
            )
            if member is None:
                raise NotFoundError("Your member record wasn't found. Contact the gym.")
            gym = await s.get_one(Gym, ctx.tenant_id)
            today = local_today(gym.timezone)
            base = select(AttendanceRecord).where(
                AttendanceRecord.gym_id == ctx.tenant_id,
                AttendanceRecord.member_id == member.id,
                AttendanceRecord.voided_at.is_(None),
            )
            month = int(
                await s.scalar(
                    select(func.count()).select_from(
                        base.where(AttendanceRecord.local_date >= today.replace(day=1)).subquery()
                    )
                )
                or 0
            )
            last30 = int(
                await s.scalar(
                    select(func.count()).select_from(
                        base.where(
                            AttendanceRecord.local_date > today - timedelta(days=30)
                        ).subquery()
                    )
                )
                or 0
            )
            recent = list(
                await s.scalars(base.order_by(AttendanceRecord.check_in_at.desc()).limit(30))
            )
            branches = await self._branch_names(s, ctx.tenant_id)
            return {
                "visits_this_month": month,
                "visits_last_30_days": last30,
                "last_visit_at": recent[0].check_in_at if recent else None,
                "recent": [
                    {
                        "date": r.local_date.isoformat(),
                        "check_in_at": r.check_in_at.isoformat(),
                        "check_out_at": r.check_out_at.isoformat() if r.check_out_at else None,
                        "branch_name": branches.get(r.branch_id, ""),
                    }
                    for r in recent
                ],
            }


class IngestService:
    """Device- and agent-facing operations (no user context)."""

    def __init__(self, res: Resources) -> None:
        self.res = res
        self.limiter = rl.RateLimiter(res.redis)

    async def _gym_accepts(self, gym_id: uuid.UUID) -> None:
        async with self.res.db.global_transaction() as s:
            status = await s.scalar(select(Gym.status).where(Gym.id == gym_id))
        if status in (None, GymStatus.CLOSED, GymStatus.SUSPENDED):
            raise ForbiddenError("This gym can't receive attendance right now")
        if not (await EntitlementService(self.res).get(gym_id)).enabled(
            F.BIOMETRIC_ATTENDANCE.value
        ):
            raise ForbiddenError("Biometric attendance isn't included in this gym's plan")

    async def _agent_from_token(self, token: str) -> tuple[uuid.UUID, uuid.UUID]:
        cred = await resolve_credential(self.res, "agent", token_key(token)) if token else None
        if cred is None:
            raise UnauthenticatedError("Invalid agent credential")
        await self.limiter.hit(AGENT_LIMIT, str(cred.id))
        await self._gym_accepts(cred.gym_id)
        return cred.gym_id, cred.subject_id

    async def agent_events(self, token: str, body: AgentEventsBody) -> dict[str, Any]:
        gym_id, agent_id = await self._agent_from_token(token)
        accepted = duplicates = 0
        rejected: list[str] = []
        async with self.res.db.tenant_transaction(gym_id) as s:
            agent = await s.get_one(IntegrationAgent, agent_id)
            if agent.status != "active":
                raise ForbiddenError("This agent is disabled")
            devices = {
                d.id: d
                for d in await s.scalars(
                    select(BiometricDevice).where(
                        BiometricDevice.gym_id == gym_id, BiometricDevice.agent_id == agent_id
                    )
                )
            }
            grouped: dict[uuid.UUID, list[Punch]] = {}
            for e in body.events:
                device = devices.get(e.device_id)
                if device is None or device.status != "active":
                    rejected.append(f"{e.device_id}: unknown or disabled device")
                    continue
                grouped.setdefault(device.id, []).append(
                    Punch(
                        e.device_user_ref.strip(),
                        e.punched_at,
                        e.direction,
                        e.verify_mode,
                        e.raw or {},
                    )
                )
            for device_id, punches in grouped.items():
                r = await store_punches(s, devices[device_id], punches, "agent", agent_id=agent_id)
                accepted += r.new
                duplicates += r.duplicates
                if r.rejected:
                    rejected.append(
                        f"{device_id}: {r.rejected} punch(es) outside the accepted time range"
                    )
            agent.last_heartbeat_at, agent.version = utcnow(), body.agent_version
        if accepted:
            await schedule_processing(self.res, gym_id)
        return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected[:50]}

    async def agent_heartbeat(self, token: str, body: AgentHeartbeatBody) -> dict[str, Any]:
        gym_id, agent_id = await self._agent_from_token(token)
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            agent = await s.get_one(IntegrationAgent, agent_id)
            if agent.status != "active":
                raise ForbiddenError("This agent is disabled")
            agent.last_heartbeat_at, agent.version, agent.hostname, agent.last_error = (
                now,
                body.version,
                body.hostname,
                body.error,
            )
            gym = await s.get_one(Gym, gym_id)
            devices = list(
                await s.scalars(
                    select(BiometricDevice).where(
                        BiometricDevice.gym_id == gym_id,
                        BiometricDevice.agent_id == agent_id,
                        BiometricDevice.status == "active",
                    )
                )
            )
            status = {d.device_id: d for d in body.devices}
            for d in devices:
                st = status.get(d.id)
                if st is not None:
                    d.last_error = (
                        None if st.reachable else (st.error or "Not reachable from the agent")
                    )
                    if st.reachable:
                        d.last_seen_at = now
            return {
                "server_time": now,
                "latest_agent_version": LATEST_AGENT_VERSION,
                "devices": [
                    {
                        "device_id": d.id,
                        "name": d.name,
                        "manufacturer": d.manufacturer,
                        "model": d.model,
                        "direction_mode": d.direction_mode,
                        "timezone": d.timezone or gym.timezone,
                    }
                    for d in devices
                ],
            }

    async def adms_device(self, serial: str, client_ip: str | None) -> tuple[uuid.UUID, uuid.UUID]:
        """Serial → (gym, device), enforcing the device's IP allow-list (ADMS has no auth)."""
        cred = (
            await resolve_credential(self.res, "adms_serial", serial_key(serial))
            if serial
            else None
        )
        if cred is None:
            raise UnauthenticatedError("Unknown device")
        await self.limiter.hit(ADMS_LIMIT, str(cred.id))
        await self._gym_accepts(cred.gym_id)
        async with self.res.db.tenant_transaction(cred.gym_id) as s:
            device = await s.get_one(BiometricDevice, cred.subject_id)
            if device.status != "active":
                raise ForbiddenError("Device disabled")
            if device.ip_allowlist and client_ip not in device.ip_allowlist:
                raise ForbiddenError("Address not allowed for this device")
            device.last_seen_at = utcnow()
        return cred.gym_id, cred.subject_id

    async def adms_upload(
        self, gym_id: uuid.UUID, device_id: uuid.UUID, punches: list[Punch], rejected: int
    ) -> int:
        async with self.res.db.tenant_transaction(gym_id) as s:
            device = await s.get_one(BiometricDevice, device_id)
            result = await store_punches(s, device, punches, "adms")
            if rejected:
                device.last_error = f"{rejected} unreadable line(s) in the last upload"
        if result.new:
            await schedule_processing(self.res, gym_id)
        return len(punches)
