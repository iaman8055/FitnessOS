# Architectural Decision Records

Format: context → decision → consequences. Status values: Proposed, Accepted, Superseded. All are **Proposed** until Phase 0 is approved.

### ADR-001 Modular monolith
**Decision:** One FastAPI codebase with strict module boundaries (router/service/repository per module, cross-module calls via service interfaces, outbox for async).
**Why:** Small team, single VPS, transactional consistency across members/payments/attendance. Microservices would add ops cost with no benefit yet.
**Consequence:** Boundary discipline is enforced by convention + an import-lint test (`import-linter`).

### ADR-002 Global user identity + per-gym membership (`users` + `gym_users`)
**Why:** Trainers and even members can belong to more than one gym. Login identity should be stable and tenant membership explicit.
**Consequence:** Tokens are scoped to one gym at a time, with a tenant switcher.

### ADR-003 Shared schema + `gym_id` + PostgreSQL RLS (FORCE, fail-closed)
**Alternatives rejected:** schema-per-tenant (migration fan-out, pool explosion), DB-per-tenant (ops cost).
**Consequence:** Every tenant table needs the policy (tested). Platform code uses a separate BYPASSRLS role confined by import rules.

### ADR-004 Composite foreign keys `(gym_id, id)`
**Why:** Makes cross-tenant references structurally impossible, as a second guard next to RLS.
**Consequence:** Slightly wider FKs/indexes; acceptable.

### ADR-005 JWT access (15 min, memory) + opaque rotating refresh token (httpOnly cookie, hashed in DB)
**Why:** Short-lived stateless access with revocable, theft-detectable sessions. Avoids storing tokens in localStorage.
**Consequence:** Same-origin deployment through Nginx is required for the cookie (`__Host-` prefix).

### ADR-006 Permissions: keys in code, role mappings in DB; entitlements: catalog in code+DB, plan mappings in DB
**Why:** Endpoints must reference stable keys, while business configuration stays editable (master prompt rules 9–10).

### ADR-007 Typed API client generated from OpenAPI
**Decision:** `openapi-typescript` (+ `openapi-fetch`) with TanStack Query.
**Why:** Prevents frontend/backend drift; satisfies "typed API models". TanStack Query (not in the original stack) handles caching, retries and pagination state.

### ADR-008 Plan versioning (workouts & nutrition) with immutable published versions
**Why:** Members' history must reflect what was actually assigned; AI drafts need a review trail.

### ADR-009 Money as integer minor units + plan-term snapshots on member subscriptions
**Why:** No float errors; editing a plan never rewrites past revenue or contracts.

### ADR-010 PWA offline = read-only cache in v1
**Decision:** Cache app shell + today's workout/nutrition. No silent offline mutation queue.
**Why:** Offline writes to payments/attendance/logs create conflict and integrity risks. Workout set logging offline can be added later with explicit sync UI.
**Tool:** Serwist (maintained successor to next-pwa).

### ADR-011 Biometric: store no templates; raw events append-only; one validated adapter at a time
**Why:** Privacy (DPDP), honesty about compatibility, re-derivable attendance.

### ADR-012 Nutrition calculation methods
- BMI = kg / m². Display WHO adult categories; for South Asian members, optionally show the WHO Asian cut-offs (≥23 overweight risk, ≥27.5 high risk) as configured by the gym. BMI is **never** the sole input to targets.
- BMR: **Mifflin-St Jeor** by default; **Katch-McArdle** when a trusted body-fat % is recorded.
- TDEE = BMR × activity factor (1.2 / 1.375 / 1.55 / 1.725 / 1.9).
- Calorie target by goal: fat loss −15 to −20 % (default −15 %), maintenance 0, muscle gain +5 to +10 % (default +10 %). Floor: never below BMR and never below 1,200 kcal (women) / 1,500 kcal (men) in automated output.
- Protein: 1.6 g/kg (default, range 1.2–2.2) of body weight; for BMI ≥ 30 use adjusted/goal weight to avoid inflated targets.
- Safety: age < 18, age > 65, pregnancy/lactation or medical flags → no automated targets; show "Ask your trainer/healthcare professional" and require a trainer-set target.
- Every result carries `method`, `inputs`, `version` and the label "estimate".
**Consequence:** Pure-function `calculations` package with table-driven unit tests against published reference examples.

### ADR-013 Tooling: uv (Python), pnpm (Node), structlog, Vitest, Ruff, mypy
**Why:** Fast reproducible installs with lockfiles; structured logs; standard lint/type tooling. (pnpm because npm 8.9 here is outdated, and Corepack provides pnpm without global installs.)

### ADR-014 IDs: UUIDv7
**Why:** Non-enumerable like UUIDv4 but time-ordered for index locality. Generated app-side.

### ADR-015 RustFS replaces MinIO for local S3-compatible storage (Phase 1)
**Context:** MinIO stopped publishing community Docker images (the `minio/minio` Docker Hub repository returns no tags as of 2026-11).
**Decision:** Development uses `rustfs/rustfs` (Apache-2.0, S3-compatible, actively released; pinned `1.0.7`). Application code talks only the S3 API through `ObjectStorage`, so production can use R2/B2/S3 unchanged.
**Consequence:** Bucket creation in dev is done by `python -m app.scripts.ensure_bucket` (run by the `migrate` service; refuses to run in production).

### ADR-016 Uvicorn's process manager instead of Gunicorn (Phase 1)
**Decision:** Production runs `uvicorn --workers N` (Uvicorn's built-in supervisor) rather than Gunicorn + `uvicorn.workers`, which is deprecated.
**Consequence:** One fewer dependency. Worker count via `WEB_CONCURRENCY`.

### ADR-017 PostgreSQL 17 (Phase 1)
**Decision:** Pin `postgres:17-alpine` (the docs said 16+). Nothing depends on 17-only features yet.
