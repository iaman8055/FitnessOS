# FitnessOS — Architecture

Status: **Phase 0 draft — awaiting approval**
Related: [DATABASE_DESIGN.md](DATABASE_DESIGN.md) · [API_DESIGN.md](API_DESIGN.md) · [SECURITY.md](SECURITY.md) · [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) · [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) · [DECISIONS.md](DECISIONS.md)

---

## 1. Product architecture

FitnessOS is a multi-tenant SaaS. One **tenant = one gym business**. A gym business has one or more **branches**.

| Actor | Surface | Scope |
|---|---|---|
| Platform Admin | `/platform` (desktop-first console) | Whole platform: gyms, SaaS plans, billing, health |
| Gym Owner / gym staff | `/gym` (desktop-first console, responsive) | One gym (tenant), optionally limited to some branches |
| Trainer | `/trainer` (responsive, tablet-friendly) | Assigned members inside one gym |
| Member | `/m` (mobile-first PWA) | Own records inside one gym |
| Biometric device / local agent | `/api/v1/integrations/biometric/*` | One registered device in one gym |
| WhatsApp (Meta Cloud API) | `/api/v1/integrations/whatsapp/webhook` | Routed to a gym by its registered phone-number ID |

The SaaS business model is enforced by **subscriptions → plans → feature entitlements + usage limits**, which are checked by the backend on every gated operation.

```mermaid
flowchart LR
  PA[Platform Admin] --> WEB
  GO[Gym Owner / Staff] --> WEB
  TR[Trainer] --> WEB
  MB[Member PWA] --> WEB
  WEB[Next.js frontend] -->|/api/v1 JSON + WS| API[FastAPI modular monolith]
  DEV[Biometric devices] -->|push protocol| API
  AGENT[Local integration agent] -->|HTTPS, device token| API
  DEV -.LAN pull.-> AGENT
  WA[WhatsApp Cloud API] -->|signed webhooks| API
  API --> PG[(PostgreSQL + RLS)]
  API --> RD[(Redis)]
  API --> S3[(S3-compatible storage)]
  API --> WK[Celery workers + beat]
  WK --> PG
  WK --> RD
  WK --> EXT[Gemini · Email · WhatsApp · Web Push · Payment provider]
```

## 2. Technical architecture (runtime containers)

| Container | Tech | Responsibility |
|---|---|---|
| `nginx` | Nginx | TLS termination, routes `/api` + `/ws` → api, everything else → web; security headers; request-size limits; basic rate limiting |
| `web` | Next.js (App Router, standalone output) | UI for all four surfaces, PWA service worker |
| `api` | FastAPI on Uvicorn (`--workers` in prod, ADR-016) | REST API, WebSockets, webhooks, device ingestion |
| `worker` | Celery | Async jobs: notifications, AI generation, attendance processing, reports, exports |
| `beat` | Celery beat | Schedules: renewal reminders, subscription lifecycle, daily summaries, retention purges |
| `postgres` | PostgreSQL 17 | System of record; Row-Level Security for tenant isolation |
| `redis` | Redis 7 | Celery broker/results, cache (entitlements, permissions), rate-limit counters, WS pub/sub |
| `storage`: RustFS (dev, ADR-015) / external S3 (prod) | S3-compatible | Private media/doc storage via presigned URLs |

Everything runs under one Docker Compose file per environment on a single Hostinger KVM VPS initially. The modular monolith can later be split by moving a module behind its own process: module boundaries (section 4) are drawn so that's possible, but it's not planned.

## 3. Backend architecture

### 3.1 Layering

```
HTTP/WS/Webhook ──► router (FastAPI APIRouter)      thin: parse, auth deps, call service, shape response
                      │
                      ▼
                   service                          business rules, transactions, permission/entitlement checks,
                      │                             emits domain events
                      ▼
                   repository                       SQLAlchemy queries only; always tenant-scoped
                      │
                      ▼
                   models (SQLAlchemy 2.x ORM)  ──► PostgreSQL (RLS enforces tenant scope a second time)
```

Rules:
1. Routers never touch the session or models directly.
2. Services own the transaction boundary (one unit of work per request/command; `async with uow:`).
3. A module may call **another module's service interface**, never another module's repository or models' internals. Read-only cross-module joins (e.g. reports) go through a dedicated query module (`analytics`, `reports`).
4. Domain events (`MemberRegistered`, `MembershipExpiring`, `AttendanceRecorded`, `PlanPublished`, …) are dispatched in-process after commit and, when they need async work, written to an **outbox table** in the same transaction and picked up by workers. This avoids "row committed but notification lost" bugs.
5. Pydantic schemas live with their module (`modules/<m>/schemas.py`); shared primitives (pagination, money, errors) in `app/schemas`.

### 3.2 Backend directory structure

Adjusted from the master prompt (changes listed in §12):

```
backend/
  pyproject.toml            # uv-managed; ruff, mypy, pytest config
  app/
    main.py                 # app factory, router registration, lifespan
    core/                   # config (pydantic-settings), logging, errors, ids, clock, money
    database/               # engine, session, UoW, base model, mixins, RLS session hook
    security/               # hashing, JWT, refresh tokens, permission engine, entitlement engine, crypto
    middleware/             # request-id, access log, security headers, rate limit
    modules/
      auth/  tenants/  platform_admin/  subscriptions/  gyms/  branches/
      staff/                # gym staff + custom roles (new; see §12)
      members/  trainers/  memberships/  payments/
      attendance/  biometrics/
      exercises/  workouts/  nutrition/  body_metrics/  ai_plans/
      community/  competitions/  events/  notices/  achievements/
      leads/  whatsapp/  notifications/
      analytics/  reports/  files/  audit/
        # each module: router.py, schemas.py, models.py, repository.py, service.py,
        #              permissions.py (permission keys it declares), events.py, tasks.py (optional)
    integrations/           # provider adapters behind interfaces
      ai/  (base.py, gemini.py)        payments/ (base.py, razorpay.py?)
      email/ (base.py, smtp.py)        whatsapp/ (base.py, meta_cloud.py)
      push/  (webpush.py)              storage/  (s3.py)
      biometric/ (base.py, zkteco_adms.py, ...)
    background_tasks/       # celery app, tenant-aware base task, beat schedule, outbox relay
    websocket/              # connection manager, auth handshake, Redis pub/sub fan-out
    schemas/                # shared Pydantic primitives
    utils/
  migrations/               # Alembic (single linear history)
  tests/
    unit/ integration/ api/ security/   # security/ = tenant-isolation + permission matrix tests
    factories/ conftest.py
  Dockerfile
agent/                      # local biometric integration agent (Phase 11), separate Python package
```

`services/` from the master prompt is dropped as a top-level folder: services live inside their module so domain logic stays cohesive. Cross-cutting services (clock, ids, crypto) live in `core/` and `security/`.

### 3.3 Module breakdown

| Module | Responsibility | Phase |
|---|---|---|
| `auth` | Login, logout, refresh rotation, password reset, invitations, sessions, tenant switching | 2 |
| `tenants` | Tenant context resolution, gym status enforcement, tenant settings | 2–3 |
| `staff` | Gym staff accounts, gym-scoped roles & permission assignment, branch scoping | 2–5 |
| `platform_admin` | Platform dashboard, gym onboarding, suspension/reactivation, platform users | 3 |
| `gyms`, `branches` | Gym profile, timings, branding, branches | 3, 5 |
| `subscriptions` | SaaS plans, features catalog, entitlements, limits, trials, lifecycle, platform invoices | 4 |
| `members` | Member profiles, onboarding, privacy settings, notes | 6 |
| `memberships` | Gym membership plans, member subscriptions, freeze, renewal, expiry, reminders | 6 |
| `payments` | Payment records, allocations, balances, receipts, gateway abstraction | 6 |
| `trainers` | Trainer profiles, assignments, trainer workspace | 7 |
| `exercises` | Exercise library (platform-global + gym-custom) | 8 |
| `workouts` | Workout plans, versions, days, exercises, assignments, completion logs | 8 |
| `nutrition` | Foods, nutrition plans, meals, alternatives, swaps, intake tracking | 9 |
| `body_metrics` | Measurements, calculation service (BMI/BMR/TDEE/targets) | 9 |
| `ai_plans` | AI generation requests, prompt templates, drafts → review → publish | 10 |
| `biometrics` | Devices, credentials, adapters, raw events, enrollment mapping, sync logs | 11 |
| `attendance` | Processed attendance, duplicate detection, daily summaries | 11 |
| `analytics` | Peak hours, crowd estimates, dashboard aggregates (read models) | 5, 12, 16 |
| `community`, `notices`, `events`, `competitions`, `achievements` | Feed, notices, events, challenges, leaderboards, Wall of Fame | 13 |
| `leads`, `whatsapp` | Enquiry CRM, pipeline, conversation history, Meta Cloud API | 14 |
| `notifications` | In-app + email + WhatsApp + push, preferences, delivery status, retries | 6 (minimal), 15 |
| `reports` | Report definitions, CSV/PDF export jobs | 16 |
| `files` | Upload intents, presigned URLs, file metadata, tenant-scoped access | 3+ |
| `audit` | Append-only audit log of security- and money-relevant actions | 2+ |

## 4. Multi-tenant architecture

**Model: shared database, shared schema, `gym_id` on every tenant-owned row, enforced in three layers.**

Why not schema-per-tenant or DB-per-tenant: hundreds of small gyms on one VPS; migrations and connection pools would multiply per tenant, and cross-tenant platform analytics would get harder. Shared schema + RLS gives strong isolation with one migration path. ([ADR-003](DECISIONS.md))

### Layer 1 — Identity-derived tenant context (application)
- The tenant is **never taken from the request body, path or a header alone.** It comes from the access token's `gid` claim. That claim is issued only after the server has verified that the user holds an active `gym_user` record for that gym, and the server re-checks the record (cached in Redis, short TTL) on every request.
- A user who belongs to several gyms (e.g. a trainer at two gyms) picks one at login, or via `POST /auth/switch-tenant`, which issues a new token pair scoped to that gym.
- Platform Admins carry `scope=platform` tokens. They do **not** pass tenant checks implicitly. To act inside a gym (support), they use an audited "impersonation/support session" that issues a time-boxed, read-only-by-default tenant token.
- Every request resolves a `RequestContext {user_id, gym_id, gym_user_id, roles, permissions, branch_scope, entitlements}` as a FastAPI dependency.

### Layer 2 — Tenant-scoped data access (application)
- All tenant repositories inherit `TenantRepository`, which injects `WHERE gym_id = :ctx_gym_id` into every query and stamps `gym_id` on insert from context, **ignoring any client-supplied value**.
- Child rows reference parents with **composite foreign keys `(gym_id, parent_id)`**, so a row in gym A can't point at a member, plan or branch in gym B, even through a bug.

### Layer 3 — PostgreSQL Row-Level Security (database)
- The app connects as role `fitnessos_app` (no `BYPASSRLS`, not table owner). Migrations run as `fitnessos_owner`.
- At the start of each transaction the session runs `SET LOCAL app.gym_id = '<uuid>'` (and `app.scope`).
- Every tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY` with a policy `gym_id = current_setting('app.gym_id', true)::uuid`. If no tenant is set, the query returns **zero rows** (fail-closed).
- Platform-scope operations (cross-gym analytics, gym onboarding) use a separate session factory bound to role `fitnessos_platform`. Only `platform_admin`/`subscriptions`/platform `analytics` code paths may import it, and an import-lint test enforces that.

### Tenant context outside HTTP
- **Celery tasks:** a `TenantTask` base class requires `gym_id` (plus an optional `actor_id`) in every task's kwargs and sets the RLS context before the task body runs. Tasks that fan out across gyms (e.g. daily reminder scan) run at platform scope only to enumerate gym IDs, then enqueue per-gym tasks.
- **WebSockets:** the client authenticates with an access token in the first message, not the URL query string (which ends up in logs). The socket subscribes only to Redis channels named `gym:{gym_id}:…` / `user:{user_id}:…` derived from the token. It closes on token expiry unless re-authenticated.
- **Files:** object keys are `gyms/{gym_id}/{module}/{uuid}`. Downloads are presigned URLs (≤5 min) issued only after a permission check on the owning record. The bucket is private.
- **Webhooks/devices:** the tenant is resolved from a server-side lookup (device token → device → gym; WhatsApp phone-number ID → gym), never from payload fields.

### Gym status enforcement
`gyms.status ∈ {trial, active, past_due, suspended, expired, closed}`. A middleware dependency blocks writes for `suspended`/`expired` and blocks member and trainer logins for `suspended`. Owners keep read and billing access so they can pay and export. Status is cached in Redis and invalidated on change.

## 5. Authorization model (summary — details in SECURITY.md)

```
allowed = authenticated
        AND tenant_context_valid
        AND gym_status_allows(action)
        AND has_permission(ctx, "members.update")           # RBAC (DB-configurable roles)
        AND entitlement_enabled(gym, feature="nutrition")    # SaaS plan gate
        AND within_limit(gym, "members.max") (for creates)   # usage limits
        AND resource_policy(ctx, resource)                   # e.g. trainer ↔ assigned member, member ↔ self, branch scope
```

- **Permission keys are declared in code** (each module's `permissions.py`), because endpoints reference them. **Which roles have which permissions is data**: system role templates are seeded, and gyms can clone them into custom staff roles. That satisfies "don't hardcode tenant permissions".
- **Feature keys and limit keys are a catalog** in code + DB (`features` table). **Which plan grants what is data** the Platform Admin edits.

## 6. Request lifecycle

1. Nginx → `api` adds/propagates `X-Request-ID`.
2. Middleware: request-id, structured access log, security headers, rate limit (Redis token bucket keyed by IP + user).
3. Dependency `get_context()`: verify JWT (signature, exp, aud, iss), load the `gym_user` + permissions from cache, check gym status.
4. Router calls a service with `ctx`; the service opens a UoW → `SET LOCAL app.gym_id` → repository calls → commit → dispatch post-commit events.
5. Errors are mapped to the standard error envelope ([API_DESIGN.md §4](API_DESIGN.md)); unexpected errors are logged with request-id, and no stack trace goes to the client.

## 7. Background processing

- **Broker:** Redis. **Serialization:** JSON only (no pickle).
- **Queues:** `default`, `notifications`, `ai` (slow, low concurrency), `attendance` (ordered per device), `reports`.
- **Idempotency:** each task carries an idempotency key; side-effecting tasks record completion (e.g. `notification_deliveries.status`) so retries are safe.
- **Retries:** exponential backoff with jitter, max attempts per task type, then dead-letter status in DB + alert log.
- **Outbox relay:** beat runs every few seconds, claims `outbox_events` rows with `FOR UPDATE SKIP LOCKED` and enqueues tasks.
- **Schedules (beat):** subscription lifecycle (hourly), membership reminders (per-gym local time, daily), attendance daily summaries (nightly), raw event retention purge (nightly), report cleanup.

## 8. Realtime

WebSockets only where they earn their keep: owner "live check-ins" feed, in-app notification badge, plus later community reactions if needed. Implementation: FastAPI WebSocket endpoint `/ws` → Redis pub/sub fan-out, so multiple API workers work. Everything must also work without WS (polling fallback), so WS is an enhancement.

## 9. Integrations layer

Every external system sits behind an interface in `app/integrations/<kind>/base.py` with a config-selected implementation and a **fake implementation used in tests and dev**. Fakes are never available when `ENVIRONMENT=production`.

| Kind | Interface | First implementation | Notes |
|---|---|---|---|
| AI | `LLMProvider.generate_structured(template, vars, schema)` | Gemini (`google-genai` SDK, JSON schema output) | Provider + model chosen by config |
| SaaS billing | `PaymentProvider` (create order/subscription, verify webhook) | Decision pending (Razorpay likely for India) | Manual/offline billing records work without a provider |
| Member payments | Same interface, per-gym credentials | Manual recording first; gateway optional later | |
| Email | `EmailSender` | SMTP (any provider) | |
| WhatsApp | `WhatsAppClient` | Meta WhatsApp Cloud API | Official API only; templates + opt-in respected |
| Push | `PushSender` | Web Push (VAPID) | iOS needs an installed PWA (16.4+) |
| Storage | `ObjectStorage` | S3 API (RustFS dev; R2/B2/S3 prod) | |
| Biometric | `BiometricAdapter` | Chosen after device survey (ZKTeco/eSSL ADMS push is the leading candidate) | No universal-compatibility claim |

## 10. Biometric attendance architecture

```mermaid
flowchart LR
  D1[Device w/ cloud push<br/>e.g. ADMS-capable] -->|HTTP push| ING
  D2[LAN-only device] -->|vendor SDK / TCP| AG[Local agent<br/>offline queue] -->|HTTPS + device token| ING
  V[3rd-party attendance vendor API] -->|poll/webhook| ING
  ING[Ingestion endpoint<br/>auth · rate limit · size limit] --> RAW[(raw_attendance_events<br/>append-only, partitioned)]
  RAW --> P[attendance worker]
  P -->|validate · map device_user_id → member · dedupe| ATT[(attendance_records)]
  P -->|unmapped| UNM[unmapped queue for staff]
  ATT --> AGG[(daily/hourly summaries)] --> DASH[Dashboards · peak hours · competitions]
```

- **Ingestion is dumb and durable:** authenticate the device, persist the raw payload, acknowledge. Processing happens asynchronously, so a slow mapping step never makes a device retry or drop punches.
- **Idempotency:** unique `(device_id, device_user_ref, punched_at, direction)` on raw events, so re-sent batches are harmless.
- **Duplicate detection:** configurable window per gym (e.g. repeated punches within 10 min = one check-in).
- **Mapping:** `biometric_enrollments(device_id or gym-wide, device_user_ref → member_id)`. Unknown refs land in "unmapped events" for staff to resolve; nothing is ever auto-guessed.
- **No fingerprint/face templates are stored in the cloud.** Templates stay on the device. FitnessOS stores only the device-side user reference and punch events. This is a deliberate privacy decision (see SECURITY.md §9).
- **Occupancy honesty:** most gym devices log entry only. Without reliable exit events FitnessOS shows "historical attendance" and "estimated crowd", never "live occupancy". Live occupancy is unlocked per branch only when the device setup provides in/out direction.
- **Local agent** (`agent/`, Phase 11): a small Python service (Windows service / Linux systemd / Docker) on the gym LAN. It pulls from devices via the vendor protocol, buffers to local SQLite while offline, uploads with retries, authenticates with a per-agent credential, auto-checks its version, and logs locally plus to the cloud. It's built only for device families that have been validated.

## 11. AI architecture

```mermaid
flowchart LR
  CTX[Member context builder<br/>goals, metrics, prefs, restrictions,<br/>experience, equipment] --> REQ[ai_generation_requests]
  REQ -->|Celery 'ai' queue| PROV[LLMProvider → Gemini<br/>structured JSON schema]
  PROV --> VAL[Pydantic validation +<br/>domain rules: exercise IDs exist,<br/>macros sum, calorie floor]
  VAL -->|valid| DRAFT[Plan version: status=draft<br/>origin=ai_assisted]
  VAL -->|invalid| RETRY[1 repair retry → else failed]
  DRAFT --> REV[Trainer review & edit] --> APP[Approve] --> PUB[Publish → member sees plan]
```

- Prompt templates are versioned files in `app/modules/ai_plans/prompts/`, and each version is registered in the DB so every generation records which template + model produced it.
- **Minimum necessary data**: the context builder sends no name, phone or email, only an opaque member reference + fitness-relevant fields.
- **Grounding**: workout generation is constrained to exercises in the gym's exercise library (IDs passed in context). Nutrition generation is constrained to the food database and the member's recorded restrictions. Output that references unknown IDs is rejected.
- **Nothing AI-generated reaches a member without trainer approval.** Plans keep `origin` (manual / ai_assisted) and an author/approver audit trail. Member UI uses product language ("My Workout Plan"). A neutral disclosure ("prepared with assistance from automated tools and reviewed by your trainer") appears in plan info and the terms. A trainer is never shown as the sole author of AI-drafted content in records.
- Logging: tokens, latency, model, template version, status, and a redacted request/response stored for a limited retention period.
- Entitlement: `ai_plans` feature + monthly generation limit per plan.

## 12. Frontend architecture

- **Next.js App Router + TypeScript**, route groups per surface: `app/(auth)`, `app/platform`, `app/gym`, `app/trainer`, `app/m` (member). Each has its own layout.
- **Data fetching:** client components use **TanStack Query** over a typed API client. Types are **generated from the FastAPI OpenAPI schema** (`openapi-typescript`), so frontend and backend can't drift silently ([ADR-007](DECISIONS.md)).
- **Auth in the browser:** access token in memory, refresh token in an httpOnly cookie on the same site (Nginx serves both under one origin). A Next middleware checks for the refresh cookie *only* for UX redirects. Real authorization is always the API.
- **Forms:** React Hook Form + Zod. Zod schemas mirror backend validation for UX, and the backend stays authoritative.
- **UI kit:** shadcn/ui (Radix) themed by FitnessOS tokens, Lucide icons, Recharts, TanStack Table, Framer Motion for small transitions.
- **PWA:** web manifest + service worker (Serwist), app-shell caching, read-only offline cache for today's workout and nutrition plan, Web Push. Mutations made offline are **not** queued silently in v1. The UI says "you're offline" instead ([ADR-010](DECISIONS.md)).

```
frontend/
  app/ (auth)/ platform/ gym/ trainer/ m/          # route groups & layouts
  components/ ui/ layouts/ dashboard/ charts/ tables/ forms/ fitness/ nutrition/ community/ states/
  features/<domain>/                                # hooks, query keys, components per domain
  lib/ api/ (client.ts, generated/schema.d.ts) auth/ utils/
  hooks/  types/  config/  public/  tests/ (unit: Vitest + Testing Library; e2e: Playwright)
```
Deviation from the master prompt: `member/` → `m/` (short member URL for the PWA), `services/` folded into `lib/api` + `features/*`, and an added `components/states/` (loading, empty and error components used everywhere).

## 13. Observability

- Structured JSON logs (structlog) with `request_id`, `gym_id`, `user_id`, and PII redaction filters.
- `/health/live` (process up) and `/health/ready` (DB, Redis, storage reachable) for Compose healthchecks and uptime monitoring.
- Error tracking: Sentry-compatible SDK, optional via env (GlitchTip can be self-hosted).
- Metrics: Prometheus `/metrics` on the internal network (later phase). Uptime monitoring (Uptime Kuma or external) in Phase 19.

## 14. Deployment architecture (target: Hostinger KVM VPS)

```
Internet ─► Nginx (443, Let's Encrypt/certbot, HTTP→HTTPS, HSTS)
              ├─ /           → web:3000
              ├─ /api, /ws   → api:8000
              └─ /iclock/*   → api:8000  (only if ADMS devices need their fixed path; isolated rate limits)
Private Docker network: api, worker, beat, postgres, redis
Postgres/Redis: no public ports. UFW: 22 (key-only SSH), 80, 443.
Backups: nightly pg_dump (+ WAL archiving later) → encrypted → off-site S3 bucket; restore drill documented.
CI/CD: GitHub Actions → lint/type/test → build images → push to GHCR → SSH deploy (compose pull + migrate + up).
```

Sizing guidance (to validate in Phase 19): KVM 2 (2 vCPU / 8 GB) for launch, then move Postgres to a separate VPS or managed DB as the first scaling step.

## 15. Changes from the master prompt's suggested structure

| Change | Reason |
|---|---|
| Added `staff`, `exercises`, `achievements`, `ai_plans` modules | They have distinct data and permissions; folding them into `gyms`/`workouts`/`community` would blur boundaries |
| Dropped top-level `backend/app/services/` and `config/` | Services live inside modules; config lives in `core/config.py` |
| Frontend `member/` → `m/` | Short PWA scope and URL |
| Frontend `services/` → `lib/api` + `features/*` | Generated typed client + per-feature hooks |
| Added `agent/` package | Local biometric agent is a separately deployable program |
| Added TanStack Query, Serwist, structlog, uv | See DECISIONS.md |
