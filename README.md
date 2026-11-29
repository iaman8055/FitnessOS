# FitnessOS

Multi-tenant gym management & fitness SaaS: platform administration, gym operations, memberships and payments, trainers, workout and nutrition plans, AI-assisted personalization (trainer-approved), biometric attendance, peak-hour analytics, community, competitions, WhatsApp enquiry CRM, notifications and reporting.

> **Status:** Phase 1 (project initialization) complete. There is no business functionality yet; Phase 2 (authentication & authorization) is next. See [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router) · TypeScript 5.9 · Tailwind CSS 4 · shadcn-style components on Radix · Lucide · TanStack Query · openapi-fetch (typed client generated from OpenAPI) |
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2 (async, asyncpg) · Alembic · Pydantic v2 · Celery · structlog |
| Data | PostgreSQL 17 with Row-Level Security · Redis 8 · S3-compatible storage (RustFS in dev) |
| Infra | Docker Compose · Nginx · (Hostinger KVM VPS, Phase 19) · GitHub Actions |
| Testing | Pytest · Vitest + Testing Library · Playwright |

## Repository layout

```
FitnessOS/
  backend/            FastAPI modular monolith
    app/              core/ database/ middleware/ modules/ integrations/ background_tasks/ scripts/
    migrations/       Alembic (async)
    tests/            unit/ (no infra) · integration/ (needs the Compose stack)
    openapi.json      committed API schema; source of the frontend's generated types
  frontend/           Next.js app: /platform /gym /trainer (consoles) · /m (member app) · /status
  infra/              nginx/nginx.conf · postgres/init/01-roles.sh
  scripts/            dev.ps1 (Windows) · dev.sh (Unix): developer commands
  docs/               architecture, database, API, security, design system, roadmap, ADRs
  docker-compose.yml  local stack
```

## Quick start (Docker)

Prerequisites: Docker Desktop (or Docker Engine + Compose v2).

```powershell
.\scripts\dev.ps1 setup      # creates .env + backend/.env from the examples, installs deps
docker compose up -d --build
```
```bash
./scripts/dev.sh setup && docker compose up -d --build
```

Open **http://localhost:8080** (Nginx). The **System status** page (`/status`) reads live readiness from the API.

| Service | Purpose | Host access (dev) |
|---|---|---|
| nginx | Single origin: `/` → web, `/api` + `/ws` → api | `localhost:8080` |
| web | Next.js (standalone build) | via Nginx |
| api | FastAPI. OpenAPI docs at `/api/v1/docs` (dev only) | via Nginx |
| worker / beat | Celery worker + scheduler (heartbeat every 30 s) | — |
| migrate | One-shot: `alembic upgrade head` + create dev bucket | — |
| postgres | PostgreSQL 17 (roles bootstrapped by `infra/postgres/init`) | `127.0.0.1:5432` |
| redis | Redis 8, password-protected | `127.0.0.1:6380` |
| storage | RustFS S3 API / console | `127.0.0.1:9000` / `:9001` |

## Host-side development (hot reload)

```powershell
.\scripts\dev.ps1 infra   # postgres, redis, storage, migrations in Docker
.\scripts\dev.ps1 api     # FastAPI on :8000 with --reload (reads backend/.env)
.\scripts\dev.ps1 web     # Next.js on :3000; /api is rewritten to :8000
```

## Common commands

| Command | What it does |
|---|---|
| `dev lint` | ruff, ruff-format, mypy (strict), eslint, tsc |
| `dev test` | backend unit tests + frontend unit tests (no infrastructure needed) |
| `dev test-integration` | backend tests inside the running `api` container (DB, RLS, Redis, storage, Celery) |
| `dev e2e` | Playwright smoke tests against `http://localhost:8080` |
| `dev typegen` | export `backend/openapi.json` and regenerate `frontend/lib/api/generated/schema.d.ts` |
| `dev migrate` / `dev revision` | apply / autogenerate Alembic migrations |

(`dev` = `.\scripts\dev.ps1` on Windows, `./scripts/dev.sh` elsewhere.)

## Health checks

- `GET /health/live`: process is up (container healthchecks; not exposed through Nginx).
- `GET /api/v1/health/ready`: PostgreSQL, Redis and object storage reachable (503 if not). Also reports the worker heartbeat (informational). Error details are hidden in production.

## Environment & secrets

All configuration comes from environment variables. `.env.example` (Compose) and `backend/.env.example` (host-side API) list every variable. `.env` files are gitignored. Never commit real secrets.

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System, backend, multi-tenancy, integrations, biometric, AI, frontend, deployment |
| [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | Conventions, RLS, entity catalog, ERDs, indexes, integrity |
| [docs/API_DESIGN.md](docs/API_DESIGN.md) | Conventions, errors, pagination, endpoint catalog, WebSocket protocol |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model, auth, authorization, isolation, privacy, audit |
| [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Tokens, typography, layouts, components, states, accessibility |
| [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | Phase checklist, scope, dependency map, risks, env setup, open questions |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Architectural decision records |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | Known issues, gaps, pending integrations |
| [CHANGELOG.md](CHANGELOG.md) | Changes per phase |
