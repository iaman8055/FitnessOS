"""FitnessOS API application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.resources import Resources
from app.middleware.request_id import RequestIdMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.modules.ai_plans.router import me_router as me_ai_router
from app.modules.ai_plans.router import router as ai_router
from app.modules.analytics import router as analytics
from app.modules.attendance import router as attendance
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.branches.router import router as branches_router
from app.modules.community import router as community
from app.modules.files.router import router as files_router
from app.modules.gyms.branding import router as branding_router
from app.modules.gyms.router import router as gym_profile_router
from app.modules.health.router import router as health_router
from app.modules.invitations.router import auth_router as invitation_auth_router
from app.modules.invitations.router import gym_router as invitation_gym_router
from app.modules.leads.router import router as leads_router
from app.modules.members.me_router import router as me_router
from app.modules.members.router import router as members_router
from app.modules.memberships.router import plans_router as membership_plans_router
from app.modules.memberships.router import reminders_router, terms_router
from app.modules.notifications import router as notifications
from app.modules.nutrition import router as nutrition
from app.modules.payments.router import reports_router
from app.modules.payments.router import router as payments_router
from app.modules.platform_admin.router import router as platform_router
from app.modules.reports import router as reports
from app.modules.staff.router import router as staff_router
from app.modules.subscriptions import invoice_docs
from app.modules.subscriptions.router import gym_router as billing_gym_router
from app.modules.subscriptions.router import platform_router as billing_platform_router
from app.modules.trainers.router import (
    assignments_router,
    sessions_router,
    trainers_router,
    workspace_router,
)
from app.modules.whatsapp import router as whatsapp
from app.modules.workouts.router import assignments_router as workout_assignments_router
from app.modules.workouts.router import exercises_router, plans_router
from app.modules.workouts.router import me_router as me_workouts_router

logger = structlog.stdlib.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.resources = Resources.create(settings)
        logger.info("startup", environment=settings.environment, version=settings.app_version)
        try:
            yield
        finally:
            await app.state.resources.close()
            logger.info("shutdown")

    docs = settings.docs_enabled and not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        openapi_url=f"{settings.api_prefix}/openapi.json" if docs else None,
        docs_url=f"{settings.api_prefix}/docs" if docs else None,
        redoc_url=None,
    )

    # Middleware order: last added runs first → request id wraps everything.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-FOS-CSRF"],
        )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    # Container/infra probes hit /health/*; browsers go through Nginx at /api/v1/health/*.
    app.include_router(health_router, prefix="/health", include_in_schema=False)
    app.include_router(health_router, prefix=f"{settings.api_prefix}/health")

    api = settings.api_prefix
    app.include_router(auth_router, prefix=f"{api}/auth")
    app.include_router(invitation_auth_router, prefix=f"{api}/auth")
    app.include_router(staff_router, prefix=f"{api}/gym")
    app.include_router(invitation_gym_router, prefix=f"{api}/gym/invitations")
    app.include_router(audit_router, prefix=f"{api}/gym")
    app.include_router(gym_profile_router, prefix=f"{api}/gym")
    app.include_router(branding_router, prefix=f"{api}/gyms")
    app.include_router(branches_router, prefix=f"{api}/gym/branches")
    app.include_router(files_router, prefix=f"{api}/gym/files")
    app.include_router(platform_router, prefix=f"{api}/platform")
    app.include_router(billing_platform_router, prefix=f"{api}/platform")
    app.include_router(billing_gym_router, prefix=f"{api}/gym")
    app.include_router(invoice_docs.platform_router, prefix=f"{api}/platform")
    app.include_router(invoice_docs.gym_router, prefix=f"{api}/gym")
    app.include_router(members_router, prefix=f"{api}/gym/members")
    app.include_router(membership_plans_router, prefix=f"{api}/gym/membership-plans")
    app.include_router(terms_router, prefix=f"{api}/gym/member-subscriptions")
    app.include_router(reminders_router, prefix=f"{api}/gym/reminder-rules")
    app.include_router(payments_router, prefix=f"{api}/gym/payments")
    app.include_router(reports_router, prefix=f"{api}/gym/reports")
    app.include_router(me_router, prefix=f"{api}/me")
    app.include_router(trainers_router, prefix=f"{api}/gym/trainers")
    app.include_router(assignments_router, prefix=f"{api}/gym/trainer-assignments")
    app.include_router(sessions_router, prefix=f"{api}/gym/pt-sessions")
    app.include_router(workspace_router, prefix=f"{api}/gym/trainer")
    app.include_router(exercises_router, prefix=f"{api}/gym/exercises")
    app.include_router(plans_router, prefix=f"{api}/gym/workout-plans")
    app.include_router(workout_assignments_router, prefix=f"{api}/gym/workout-assignments")
    app.include_router(me_workouts_router, prefix=f"{api}/me/workouts")
    app.include_router(nutrition.progress_router, prefix=f"{api}/gym/members")
    app.include_router(nutrition.targets_router, prefix=f"{api}/gym/members")
    app.include_router(nutrition.foods_router, prefix=f"{api}/gym/foods")
    app.include_router(nutrition.plans_router, prefix=f"{api}/gym/nutrition-plans")
    app.include_router(nutrition.assignments_router, prefix=f"{api}/gym/nutrition-assignments")
    app.include_router(nutrition.me_progress_router, prefix=f"{api}/me")
    app.include_router(nutrition.me_nutrition_router, prefix=f"{api}/me")
    app.include_router(ai_router, prefix=f"{api}/gym/ai")
    app.include_router(me_ai_router, prefix=f"{api}/me")
    app.include_router(attendance.unmapped_router, prefix=f"{api}/gym/attendance")
    app.include_router(attendance.attendance_router, prefix=f"{api}/gym/attendance")
    app.include_router(attendance.devices_router, prefix=f"{api}/gym/devices")
    app.include_router(attendance.agents_router, prefix=f"{api}/gym/attendance-agents")
    app.include_router(attendance.enrollments_router, prefix=f"{api}/gym/enrollments")
    app.include_router(attendance.me_router, prefix=f"{api}/me")
    app.include_router(analytics.router, prefix=f"{api}/gym/analytics")
    app.include_router(analytics.me_router, prefix=f"{api}/me")
    app.include_router(community.community_router, prefix=f"{api}/gym/community")
    app.include_router(community.notices_router, prefix=f"{api}/gym/notices")
    app.include_router(community.events_router, prefix=f"{api}/gym/events")
    app.include_router(community.competitions_router, prefix=f"{api}/gym/competitions")
    app.include_router(community.achievements_router, prefix=f"{api}/gym/achievements")
    app.include_router(community.me_router, prefix=f"{api}/me")
    app.include_router(leads_router, prefix=f"{api}/gym/leads")
    app.include_router(notifications.me_router, prefix=f"{api}/me")
    app.include_router(notifications.gym_router, prefix=f"{api}/gym")
    app.include_router(reports.gym_router, prefix=f"{api}/gym")
    app.include_router(reports.platform_router, prefix=f"{api}/platform")
    app.include_router(whatsapp.router, prefix=f"{api}/gym/whatsapp")
    app.include_router(whatsapp.webhook_router, prefix=f"{api}/integrations/whatsapp")
    app.include_router(attendance.integration_router, prefix=f"{api}/integrations/biometric")
    # Fixed path required by ADMS firmware (ARCHITECTURE §13: Nginx routes /iclock/* here).
    app.include_router(attendance.adms_router, prefix="/iclock")

    return app


app = create_app()
