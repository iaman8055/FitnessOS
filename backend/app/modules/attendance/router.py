"""Attendance API.

- ``/gym/attendance``: check-ins (every plan: manual check-in works without devices).
- ``/gym/devices``, ``/gym/attendance-agents``, ``/gym/enrollments``, unmapped queue: need the
  ``biometric_attendance`` plan feature.
- ``/integrations/biometric/agents/*``: local agents, authenticated by their own credential.
- ``/iclock/*`` (``adms_router``): ZKTeco/eSSL ADMS push, identified by serial + IP allow-list.
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.core.errors import AppError, UnauthenticatedError
from app.core.resources import Resources, get_resources
from app.integrations.biometric.zkteco_adms import AdmsParseError, handshake, parse_attlog
from app.modules.attendance.permissions import ATTENDANCE_READ, ATTENDANCE_RECORD, DEVICES_MANAGE
from app.modules.attendance.schemas import (
    AgentCreate,
    AgentCredentialOut,
    AgentEventsBody,
    AgentEventsResult,
    AgentHeartbeatBody,
    AgentHeartbeatResult,
    AgentOut,
    AgentUpdate,
    AttendanceOut,
    AttendancePage,
    AttendanceToday,
    AttendanceVoidBody,
    CheckInBody,
    CheckInResult,
    DeviceCreate,
    DeviceOut,
    DeviceUpdate,
    EnrollmentCreate,
    EnrollmentOut,
    MyAttendanceOut,
    ResolveResult,
    ResolveUnmappedBody,
    SyncLogOut,
    UnmappedOut,
)
from app.modules.attendance.service import AttendanceService, IngestService
from app.modules.members.me_router import member_self
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.security.context import RequestContext, _mark, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(ATTENDANCE_READ))]
Recorder = Annotated[RequestContext, Depends(require_permission(ATTENDANCE_RECORD))]
DeviceAdmin = Annotated[RequestContext, Depends(require_permission(DEVICES_MANAGE))]
Member = Annotated[RequestContext, Depends(member_self)]

attendance_router = APIRouter(tags=["attendance"])
_biometric = [Depends(require_feature(F.BIOMETRIC_ATTENDANCE))]
devices_router = APIRouter(tags=["attendance"], dependencies=_biometric)
agents_router = APIRouter(tags=["attendance"], dependencies=_biometric)
enrollments_router = APIRouter(tags=["attendance"], dependencies=_biometric)
unmapped_router = APIRouter(tags=["attendance"], dependencies=_biometric)
me_router = APIRouter(tags=["me"])


# --- attendance (every plan) ---------------------------------------------------------------


@attendance_router.get("/today", response_model=AttendanceToday)
async def today(ctx: Reader, res: Res) -> AttendanceToday:
    return AttendanceToday.model_validate(await AttendanceService(res).today(ctx))


@attendance_router.get("", response_model=AttendancePage)
async def list_attendance(
    ctx: Reader,
    res: Res,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    branch_id: uuid.UUID | None = None,
    member_id: uuid.UUID | None = None,
    source: Literal["device", "manual"] | None = None,
    include_voided: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AttendancePage:
    return AttendancePage.model_validate(
        await AttendanceService(res).list_records(
            ctx,
            date_from=date_from,
            date_to=date_to,
            branch_id=branch_id,
            member_id=member_id,
            source=source,
            include_voided=include_voided,
            page=page,
            page_size=page_size,
        )
    )


@attendance_router.post(
    "/check-ins", response_model=CheckInResult, status_code=status.HTTP_201_CREATED
)
async def check_in(body: CheckInBody, ctx: Recorder, res: Res) -> CheckInResult:
    """Front-desk check-in. Returns a warning when the membership isn't active."""
    return CheckInResult.model_validate(await AttendanceService(res).check_in(ctx, body))


@attendance_router.post("/{record_id}/void", response_model=AttendanceOut)
async def void(
    record_id: uuid.UUID, body: AttendanceVoidBody, ctx: Recorder, res: Res
) -> AttendanceOut:
    return AttendanceOut.model_validate(
        await AttendanceService(res).void(ctx, record_id, body.reason)
    )


@me_router.get("/attendance", response_model=MyAttendanceOut)
async def my_attendance(ctx: Member, res: Res) -> MyAttendanceOut:
    return MyAttendanceOut.model_validate(await AttendanceService(res).mine(ctx))


# --- unmapped punches ----------------------------------------------------------------------


@unmapped_router.get("/unmapped", response_model=list[UnmappedOut])
async def list_unmapped(ctx: Reader, res: Res) -> list[UnmappedOut]:
    return [UnmappedOut.model_validate(r) for r in await AttendanceService(res).unmapped(ctx)]


@unmapped_router.post("/unmapped/resolve", response_model=ResolveResult)
async def resolve_unmapped(body: ResolveUnmappedBody, ctx: Recorder, res: Res) -> ResolveResult:
    """Link a device user number to a member (with consent) and re-process its punches,
    or ignore it."""
    return ResolveResult.model_validate(await AttendanceService(res).resolve_unmapped(ctx, body))


# --- devices -------------------------------------------------------------------------------


@devices_router.get("", response_model=list[DeviceOut])
async def list_devices(ctx: DeviceAdmin, res: Res) -> list[DeviceOut]:
    return [DeviceOut.model_validate(d) for d in await AttendanceService(res).list_devices(ctx)]


@devices_router.post("", response_model=DeviceOut, status_code=status.HTTP_201_CREATED)
async def create_device(body: DeviceCreate, ctx: DeviceAdmin, res: Res) -> DeviceOut:
    return DeviceOut.model_validate(await AttendanceService(res).create_device(ctx, body))


@devices_router.patch("/{device_id}", response_model=DeviceOut)
async def update_device(
    device_id: uuid.UUID, body: DeviceUpdate, ctx: DeviceAdmin, res: Res
) -> DeviceOut:
    return DeviceOut.model_validate(
        await AttendanceService(res).update_device(ctx, device_id, body)
    )


@devices_router.get("/{device_id}/sync-logs", response_model=list[SyncLogOut])
async def device_logs(device_id: uuid.UUID, ctx: DeviceAdmin, res: Res) -> list[SyncLogOut]:
    rows = await AttendanceService(res).sync_logs(ctx, device_id, None)
    return [SyncLogOut.model_validate(r, from_attributes=True) for r in rows]


# --- agents --------------------------------------------------------------------------------


@agents_router.get("", response_model=list[AgentOut])
async def list_agents(ctx: DeviceAdmin, res: Res) -> list[AgentOut]:
    return [AgentOut.model_validate(a) for a in await AttendanceService(res).list_agents(ctx)]


@agents_router.post("", response_model=AgentCredentialOut, status_code=status.HTTP_201_CREATED)
async def create_agent(body: AgentCreate, ctx: DeviceAdmin, res: Res) -> AgentCredentialOut:
    agent, token = await AttendanceService(res).create_agent(ctx, body)
    return AgentCredentialOut(agent=AgentOut.model_validate(agent), token=token)


@agents_router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: uuid.UUID, body: AgentUpdate, ctx: DeviceAdmin, res: Res
) -> AgentOut:
    return AgentOut.model_validate(await AttendanceService(res).update_agent(ctx, agent_id, body))


@agents_router.post("/{agent_id}/rotate-credentials", response_model=AgentCredentialOut)
async def rotate_agent(agent_id: uuid.UUID, ctx: DeviceAdmin, res: Res) -> AgentCredentialOut:
    """Issue a new token; the old one stops working immediately."""
    agent, token = await AttendanceService(res).rotate_agent(ctx, agent_id)
    return AgentCredentialOut(agent=AgentOut.model_validate(agent), token=token)


@agents_router.get("/{agent_id}/sync-logs", response_model=list[SyncLogOut])
async def agent_logs(agent_id: uuid.UUID, ctx: DeviceAdmin, res: Res) -> list[SyncLogOut]:
    rows = await AttendanceService(res).sync_logs(ctx, None, agent_id)
    return [SyncLogOut.model_validate(r, from_attributes=True) for r in rows]


# --- enrolments ----------------------------------------------------------------------------


@enrollments_router.get("", response_model=list[EnrollmentOut])
async def list_enrollments(
    ctx: Reader, res: Res, device_id: uuid.UUID | None = None, member_id: uuid.UUID | None = None
) -> list[EnrollmentOut]:
    rows = await AttendanceService(res).list_enrollments(ctx, device_id, member_id)
    return [EnrollmentOut.model_validate(r) for r in rows]


@enrollments_router.post("", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
async def create_enrollment(body: EnrollmentCreate, ctx: Recorder, res: Res) -> EnrollmentOut:
    """Link a device user number to a member. Requires the member's recorded consent."""
    return EnrollmentOut.model_validate(await AttendanceService(res).create_enrollment(ctx, body))


@enrollments_router.delete("/{enrollment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_enrollment(enrollment_id: uuid.UUID, ctx: Recorder, res: Res) -> None:
    await AttendanceService(res).delete_enrollment(ctx, enrollment_id)


# --- local agents (machine credential) -----------------------------------------------------


async def _agent_token(authorization: Annotated[str | None, Header()] = None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthenticatedError("Agent credential required")
    return authorization[7:].strip()


agent_token = _mark(_agent_token, "integration", "agent")  # type: ignore[arg-type]
AgentToken = Annotated[str, Depends(agent_token)]
integration_router = APIRouter(tags=["integrations"])


@integration_router.post("/agents/events", response_model=AgentEventsResult)
async def agent_events(body: AgentEventsBody, token: AgentToken, res: Res) -> AgentEventsResult:
    """Batch upload from a local agent. Idempotent: re-sent punches count as duplicates."""
    return AgentEventsResult.model_validate(await IngestService(res).agent_events(token, body))


@integration_router.post("/agents/heartbeat", response_model=AgentHeartbeatResult)
async def agent_heartbeat(
    body: AgentHeartbeatBody, token: AgentToken, res: Res
) -> AgentHeartbeatResult:
    return AgentHeartbeatResult.model_validate(
        await IngestService(res).agent_heartbeat(token, body)
    )


# --- ZKTeco / eSSL ADMS push (plain-text protocol, fixed /iclock paths) ---------------------


async def _adms_serial(sn: Annotated[str, Query(alias="SN", min_length=4, max_length=40)]) -> str:
    return sn.strip().upper()


adms_serial = _mark(_adms_serial, "integration", "adms")  # type: ignore[arg-type]
Serial = Annotated[str, Depends(adms_serial)]
adms_router = APIRouter(tags=["integrations"], include_in_schema=False)


def _text(body: str, code: int = 200) -> PlainTextResponse:
    return PlainTextResponse(body, status_code=code)


async def _device(
    res: Resources, serial: str, request: Request
) -> tuple[uuid.UUID, uuid.UUID] | PlainTextResponse:
    try:
        return await IngestService(res).adms_device(
            serial, request.client.host if request.client else None
        )
    except AppError as exc:
        return _text(f"ERROR: {exc.detail}", exc.status_code)


@adms_router.get("/cdata")
async def adms_handshake(serial: Serial, request: Request, res: Res) -> PlainTextResponse:
    found = await _device(res, serial, request)
    if isinstance(found, PlainTextResponse):
        return found
    return _text(handshake(serial))


@adms_router.post("/cdata")
async def adms_upload(
    serial: Serial,
    request: Request,
    res: Res,
    table: Annotated[str, Query(max_length=20)] = "",
) -> PlainTextResponse:
    found = await _device(res, serial, request)
    if isinstance(found, PlainTextResponse):
        return found
    raw = await request.body()
    if len(raw) > 512 * 1024:
        return _text("ERROR: payload too large", 413)
    if table.upper() != "ATTLOG":
        return _text("OK")  # operation logs, photos, user info: not used
    try:
        punches, rejected = parse_attlog(raw.decode("utf-8", errors="replace"))
    except AdmsParseError as exc:
        return _text(f"ERROR: {exc}", 400)
    gym_id, device_id = found
    count = await IngestService(res).adms_upload(gym_id, device_id, punches, rejected)
    return _text(f"OK: {count}")


@adms_router.get("/getrequest")
async def adms_commands(serial: Serial, request: Request, res: Res) -> PlainTextResponse:
    found = await _device(res, serial, request)
    return found if isinstance(found, PlainTextResponse) else _text("OK")


@adms_router.post("/devicecmd")
async def adms_command_result(serial: Serial, request: Request, res: Res) -> PlainTextResponse:
    found = await _device(res, serial, request)
    return found if isinstance(found, PlainTextResponse) else _text("OK")
