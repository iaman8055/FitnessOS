# Changelog

All notable changes to FitnessOS are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/), grouped by phase.

## [Unreleased]

### Phase 1 — Project initialization (2026-11-29)
**Backend**
- FastAPI app factory with typed settings (`pydantic-settings`, secrets as `SecretStr`), structlog JSON logging with secret/PII redaction, request-ID + access-log middleware, security headers, standard error envelope for app/HTTP/validation/unhandled errors (no internals leaked).
- `/health/live` and `/api/v1/health/ready` (PostgreSQL, Redis, object storage; worker heartbeat informational; error details hidden in production). OpenAPI/Swagger at `/api/v1/docs`, disabled in production.
- Async SQLAlchemy engine + `tenant_transaction()` (transaction-local `app.gym_id`), declarative base with naming convention and mixins, RLS SQL helpers.
- Alembic (async) baseline `0001`: `citext`, `pg_trgm`, fail-closed `app_current_gym_id()`, default privileges for the runtime roles. Database roles `fitnessos_owner` / `fitnessos_app` (no BYPASSRLS) / `fitnessos_platform` created by `infra/postgres/init/01-roles.sh`.
- Celery app (JSON only, 5 queues, acks-late), beat heartbeat task, `system.ping`.
- S3 client abstraction, dev bucket bootstrap script, OpenAPI export script.
- Tests: 17 unit (no infrastructure) + 4 integration (readiness, runtime role cannot bypass RLS, RLS tenant isolation / fail-closed / WITH CHECK / no context leak, Celery round trip).

**Frontend**
- Next.js 16 App Router shell, Tailwind 4 design tokens (light consoles, dark member app), Inter + Manrope.
- Console shell (collapsible obsidian sidebar, mobile off-canvas) for Platform/Gym/Trainer; mobile-first member shell with the five-item bottom nav. Unbuilt sections show an honest "Phase N" empty state (no mock data).
- Typed API client (`openapi-fetch` + generated types), `ApiError` envelope parsing, TanStack Query provider, reusable Empty/Error/Skeleton states, live `/status` page, 404 page.
- Tests: Vitest unit tests (10) and Playwright smoke suite (desktop + mobile).

**Infrastructure**
- Docker Compose: postgres 17, redis 8, RustFS, migrate, api, worker, beat, web, nginx, all with healthchecks.
- Nginx single-origin proxy with request IDs, JSON access logs, edge rate limit, security headers.
- `.env.example` files, `.gitattributes` (LF), developer scripts `scripts/dev.ps1` / `scripts/dev.sh`, GitHub Actions CI (lint, types, tests, migrations up/down/up, OpenAPI drift check, frontend build).

**Decisions:** ADR-015 RustFS replaces MinIO (MinIO no longer publishes images), ADR-016 Uvicorn workers instead of Gunicorn, ADR-017 PostgreSQL 17.

### Phase 0 — Planning & architecture (2026-11-29)
- Added architecture, database design (entity catalog + ERDs), API design, security architecture, design system, development roadmap (phase checklist, dependency map, risks, environment plan, open questions), ADRs, known issues & pending integrations.
- No application code yet. Phase 1 starts after approval.
