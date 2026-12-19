"""/auth endpoints. The refresh token travels only in the httpOnly ``__Host-fos_rt`` cookie;
cookie-authenticated endpoints also require ``X-FOS-CSRF: 1`` (SECURITY.md §5)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.clock import utcnow
from app.core.errors import ForbiddenError, error_body
from app.core.resources import Resources, get_resources
from app.integrations.email.base import send_safely
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    CurrentGymOut,
    ForgotPasswordRequest,
    LoginRequest,
    MembershipOut,
    MeResponse,
    MessageResponse,
    ResetPasswordRequest,
    SessionOut,
    SupportSessionOut,
    SwitchTenantRequest,
    TokenResponse,
    UserOut,
)
from app.modules.auth.service import AuthService, Client, InvalidRefreshError, TokenBundle
from app.modules.auth.signup import SignupConfig, SignupRequest, signup_config
from app.modules.auth.signup import register_gym as do_register
from app.modules.gyms.branding import logo_url
from app.security.context import RequestContext, authenticated, public

router = APIRouter(tags=["auth"])

Ctx = Annotated[RequestContext, Depends(authenticated)]
Res = Annotated[Resources, Depends(get_resources)]


def _client(request: Request) -> Client:
    ua = request.headers.get("user-agent")
    return Client(
        ip=request.client.host if request.client else None, user_agent=ua[:256] if ua else None
    )


def require_csrf_header(x_fos_csrf: Annotated[str | None, Header()] = None) -> None:
    # A cross-site form can't set custom headers without a CORS preflight, which we never allow.
    if x_fos_csrf != "1":
        raise ForbiddenError("Missing X-FOS-CSRF header", code="CSRF_HEADER_REQUIRED")


def _set_refresh_cookie(response: Response, res: Resources, bundle: TokenBundle) -> None:
    max_age = int((bundle.refresh_expires_at - utcnow()).total_seconds())
    response.set_cookie(
        res.settings.refresh_cookie_name,
        bundle.refresh_token,
        max_age=max_age,
        path="/",
        secure=res.settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, res: Resources) -> None:
    response.delete_cookie(
        res.settings.refresh_cookie_name,
        path="/",
        secure=res.settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _token_response(response: Response, res: Resources, bundle: TokenBundle) -> TokenResponse:
    _set_refresh_cookie(response, res, bundle)
    return TokenResponse(
        access_token=bundle.access_token,
        expires_in=res.settings.access_token_ttl_seconds,
        expires_at=bundle.access_expires_at,
        scope=bundle.scope.value,
        gym_id=bundle.gym_id,
    )


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(public)])
async def login(
    body: LoginRequest, request: Request, response: Response, res: Res
) -> TokenResponse:
    bundle = await AuthService(res).login(
        body.identifier, body.password, body.gym_id, _client(request)
    )
    return _token_response(response, res, bundle)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses={401: {"description": "Refresh token missing, expired, revoked or reused"}},
    dependencies=[Depends(public), Depends(require_csrf_header)],
)
async def refresh(request: Request, response: Response, res: Res) -> TokenResponse | JSONResponse:
    secret = request.cookies.get(res.settings.refresh_cookie_name)
    try:
        if not secret:
            raise InvalidRefreshError("Sign in to continue")
        bundle = await AuthService(res).refresh(secret, _client(request))
    except InvalidRefreshError as exc:
        # Raising would discard our cookie header, so build the error response here.
        failed = JSONResponse(
            status_code=exc.status_code,
            content=error_body(
                status=exc.status_code, code=exc.code, title=exc.title, detail=exc.detail
            ),
        )
        _clear_refresh_cookie(failed, res)
        return failed
    return _token_response(response, res, bundle)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(public), Depends(require_csrf_header)],
)
async def logout(request: Request, res: Res) -> Response:
    await AuthService(res).logout(
        request.cookies.get(res.settings.refresh_cookie_name), _client(request)
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(response, res)
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(ctx: Ctx, res: Res) -> Response:
    await AuthService(res).logout_all(ctx)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(response, res)
    return response


@router.post("/switch-tenant", response_model=TokenResponse)
async def switch_tenant(
    body: SwitchTenantRequest, ctx: Ctx, response: Response, res: Res
) -> TokenResponse:
    bundle = await AuthService(res).switch_tenant(ctx, body.gym_id)
    return _token_response(response, res, bundle)


@router.get("/me", response_model=MeResponse)
async def me(ctx: Ctx, res: Res) -> MeResponse:
    data = await AuthService(res).me(ctx)
    user, memberships = data.user, data.memberships
    membership = next((m for m in memberships if m.gym_id == ctx.gym_id), None)
    gym_out = None
    if ctx.is_tenant and data.gym is not None and (membership or data.support):
        gym_out = CurrentGymOut(
            id=data.gym.id,
            name=data.gym.name,
            slug=data.gym.slug,
            status=data.gym.status,
            timezone=data.gym.timezone,
            kind="support" if data.support else membership.kind,  # type: ignore[union-attr]
            gym_user_id=None if data.support else membership.gym_user_id,  # type: ignore[union-attr]
            brand_color=data.gym.brand_color,
            logo_url=logo_url(data.gym),
        )
    return MeResponse(
        user=UserOut(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            phone=user.phone,
            is_platform_admin=user.is_platform_admin,
            email_verified=user.email_verified_at is not None,
        ),
        scope=ctx.scope.value,
        session_id=ctx.session_id,
        gym=gym_out,
        support=(
            SupportSessionOut(
                id=data.support.id,
                mode=data.support.mode,
                reason=data.support.reason,
                expires_at=data.support.expires_at,
            )
            if data.support
            else None
        ),
        permissions=sorted(ctx.permissions),
        memberships=[
            MembershipOut(
                gym_id=m.gym_id,
                gym_name=m.gym_name,
                gym_slug=m.gym_slug,
                gym_status=m.gym_status,
                kind=m.kind,
                status=m.status,
            )
            for m in memberships
            if m.status == "active"
        ],
    )


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(ctx: Ctx, res: Res) -> list[SessionOut]:
    sessions = await AuthService(res).list_sessions(ctx)
    return [
        SessionOut(
            id=s.id,
            scope=s.scope,
            gym_id=s.gym_id,
            created_at=s.created_at,
            last_used_at=s.last_used_at,
            expires_at=s.expires_at,
            ip=s.ip,
            user_agent=s.user_agent,
            current=s.id == ctx.session_id,
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(session_id: uuid.UUID, ctx: Ctx, res: Res) -> None:
    await AuthService(res).revoke_session(ctx, session_id)


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(public)],
)
async def forgot_password(
    body: ForgotPasswordRequest, request: Request, background: BackgroundTasks, res: Res
) -> MessageResponse:
    email = await AuthService(res).forgot_password(body.identifier, _client(request))
    if email is not None:
        background.add_task(send_safely, res.email, email)
    return MessageResponse(
        detail="If an account matches, we've emailed a link to reset the password."
    )


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(public)],
)
async def reset_password(body: ResetPasswordRequest, request: Request, res: Res) -> None:
    await AuthService(res).reset_password(body.token, body.password, _client(request))


@router.post("/password/change", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: ChangePasswordRequest, ctx: Ctx, res: Res) -> None:
    await AuthService(res).change_password(ctx, body.current_password, body.new_password)


@router.get("/signup-config", response_model=SignupConfig, dependencies=[Depends(public)])
async def get_signup_config(res: Res) -> SignupConfig:
    return await signup_config(res)


@router.post(
    "/register-gym",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(public)],
)
async def register_gym(
    body: SignupRequest, request: Request, response: Response, res: Res
) -> TokenResponse:
    """Self-serve signup: creates the owner account and a gym on a trial (when enabled)."""
    bundle = await do_register(res, body, _client(request))
    return _token_response(response, res, bundle)
