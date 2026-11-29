# FitnessOS

Multi-tenant gym management & fitness SaaS: platform administration, gym operations, memberships and payments, trainers, workout and nutrition plans, AI-assisted personalization (trainer-approved), biometric attendance, peak-hour analytics, community, competitions, WhatsApp enquiry CRM, notifications and reporting.

> **Status:** Phase 0 (planning & architecture) delivered. **No application code yet.** Phase 1 begins after the plan is approved.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js (App Router) · TypeScript · Tailwind CSS · shadcn/ui (Radix) · Lucide · Recharts · TanStack Table/Query · React Hook Form + Zod · Framer Motion · Serwist (PWA) |
| Backend | Python · FastAPI · SQLAlchemy 2.x (async) · Alembic · Pydantic v2 · Celery · Redis · WebSockets |
| Data | PostgreSQL 16+ with Row-Level Security · Redis 7 · S3-compatible storage |
| AI | Gemini API behind a provider abstraction, structured outputs |
| Infra | Docker Compose · Nginx · Hostinger KVM VPS · GitHub Actions |
| Testing | Pytest · Vitest + Testing Library · Playwright |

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

## Repository layout (planned, created in Phase 1)

```
FitnessOS/
  backend/      FastAPI modular monolith (app/, migrations/, tests/)
  frontend/     Next.js app (platform, gym, trainer, member PWA)
  agent/        Local biometric integration agent (Phase 11)
  infra/        nginx/, compose overrides, deploy scripts
  docs/         Architecture & process docs
  docker-compose.yml
  .env.example
```

## Running locally

Available from Phase 1 (`docker compose up -d`). See [DEVELOPMENT_ROADMAP.md §6](docs/DEVELOPMENT_ROADMAP.md#6-development-environment-setup-plan).
