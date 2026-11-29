# FitnessOS — API Design

Status: **Phase 0 draft — awaiting approval.**

## 1. General conventions

| Topic | Convention |
|---|---|
| Base path | `/api/v1` (version in path; breaking changes → `/api/v2` with overlap period) |
| Format | JSON, UTF-8, `snake_case` fields; timestamps ISO-8601 UTC (`2026-11-29T10:15:00Z`); dates `YYYY-MM-DD` in gym-local calendar |
| Money | `{ "amount_minor": 149900, "currency": "INR" }`; never floats |
| IDs | UUID strings |
| Auth | `Authorization: Bearer <access_jwt>`; refresh token only in httpOnly cookie on `/api/v1/auth/refresh` |
| Tenant | From token only. **No `gym_id` in paths or bodies for tenant APIs.** Platform APIs reference gyms explicitly (`/platform/gyms/{gym_id}`) because they are cross-tenant by design and require platform scope |
| Docs | OpenAPI 3.1 at `/api/v1/openapi.json`; Swagger UI `/api/docs` (disabled or auth-gated in production) |
| Client types | Frontend types generated from OpenAPI (`openapi-typescript`) on every backend change (CI check fails on drift) |

## 2. API surfaces

| Prefix | Who | Token scope |
|---|---|---|
| `/auth/*` | Everyone | none / any |
| `/platform/*` | Platform Admin | `scope=platform` |
| `/gym/*` | Owner, staff, trainers (permission-checked) | `scope=tenant` |
| `/me/*` | Member self-service (also used by staff for their own profile) | `scope=tenant` |
| `/integrations/biometric/*` | Devices & local agents | device/agent credential |
| `/integrations/whatsapp/webhook` | Meta | signature verified |
| `/integrations/payments/{provider}/webhook` | Payment provider | signature verified |
| `/ws` | Authenticated browsers | first-message token |
| `/health/live`, `/health/ready` | Infra | none (ready details hidden publicly) |

The trainer portal uses `/gym/*` endpoints. Resource policies narrow results (a trainer listing `/gym/members` gets only assigned members unless they hold `members.read_all`).

## 3. Resource style

- Plural nouns: `GET /gym/members`, `POST /gym/members`, `GET /gym/members/{id}`, `PATCH /gym/members/{id}`, `DELETE` (soft) where allowed.
- State transitions are **explicit action endpoints**, not generic PATCHes of `status`, so each gets its own permission, validation and audit entry:
  `POST /gym/member-subscriptions/{id}/freeze`, `/unfreeze`, `/cancel`, `POST /gym/members/{id}/renew`, `POST /platform/gyms/{id}/suspend`, `/reactivate`, `POST /gym/workout-plans/{id}/publish`, `POST /gym/leads/{id}/convert`.
- Nested routes only for strict ownership: `/gym/workout-plans/{id}/versions/{vid}/days`.
- `PATCH` = partial update with optimistic concurrency via `If-Match: <version>` on plans/settings → `409` on conflict.

## 4. Errors

Single envelope everywhere (RFC 9457-compatible fields):

```json
{
  "error": {
    "type": "validation_error",
    "title": "Request validation failed",
    "status": 422,
    "detail": "One or more fields are invalid.",
    "code": "VALIDATION_FAILED",
    "request_id": "01JF…",
    "errors": [{ "field": "phone", "message": "Must be E.164 format", "code": "invalid_format" }]
  }
}
```

| HTTP | `code` examples |
|---|---|
| 400 | `BAD_REQUEST` |
| 401 | `UNAUTHENTICATED`, `TOKEN_EXPIRED` (client should refresh) |
| 403 | `FORBIDDEN`, `FEATURE_NOT_IN_PLAN` (UI shows upgrade prompt), `GYM_SUSPENDED` |
| 404 | `NOT_FOUND` (also returned for **other tenants' resources**, so existence is never leaked) |
| 409 | `CONFLICT`, `VERSION_CONFLICT`, `DUPLICATE` |
| 422 | `VALIDATION_FAILED`, `USAGE_LIMIT_REACHED` (with `limit`, `current`), `INVALID_STATE_TRANSITION` |
| 429 | `RATE_LIMITED` (+ `Retry-After`) |
| 5xx | `INTERNAL_ERROR`, `UPSTREAM_UNAVAILABLE` (AI/WhatsApp/provider) |

## 5. Pagination, filtering, sorting, search

- **Offset pagination** for admin tables needing totals: `?page=1&page_size=25` (max 100) → `{ "items": [...], "page": 1, "page_size": 25, "total": 342 }`.
- **Cursor pagination** for feeds and high-volume logs (community, notifications, attendance, raw events): `?cursor=<opaque>&limit=50` → `{ "items": [...], "next_cursor": "…" | null }`.
- Filters: explicit, typed query params per endpoint (`?status=active&branch_id=…&expiring_within_days=7`). No generic filter language.
- Sorting: `?sort=-created_at,last_name` against a per-endpoint whitelist.
- Search: `?q=` (trigram on name/phone/member code, min 2 chars).
- Date ranges: `?from=2026-11-01&to=2026-11-30` (inclusive dates, gym-local).

## 6. Idempotency & concurrency

- `Idempotency-Key` header **required** on `POST /gym/payments`, `POST /gym/members/{id}/renew`, and platform billing actions. Stored 24 h per `(gym, key)`; a replay returns the original response.
- Device ingestion is idempotent by event identity (see DATABASE_DESIGN §3.8).

## 7. Rate limits (initial values, tuned later)

| Endpoint class | Limit |
|---|---|
| `POST /auth/login`, `/auth/password/*` | 5/min per IP+identifier, 20/hour per identifier, progressive lockout |
| Authenticated API | 300/min per user |
| AI generation | Plan-limited monthly + 10/min per gym |
| Device ingestion | Per device, sized to device batch behaviour |
| Webhooks | Per provider IP range + signature |

## 8. Endpoint catalog (initial, by phase)

Abbreviated. The full contract is the generated OpenAPI per phase.

**Auth (P2)**
`POST /auth/login` · `POST /auth/refresh` · `POST /auth/logout` · `POST /auth/logout-all` · `POST /auth/switch-tenant` · `GET /auth/me` (user, memberships, current permissions & entitlements) · `POST /auth/password/forgot` · `POST /auth/password/reset` · `POST /auth/invitations/{token}/accept` · `GET /auth/sessions` · `DELETE /auth/sessions/{id}`
Public self-registration: gym owners sign up via `POST /auth/register-gym` (creates trial gym, if the platform enables self-serve). Members are created by gyms and invited (no open member signup by default).

**Platform (P3–4)**
`GET /platform/dashboard` · `GET|POST /platform/gyms` · `GET|PATCH /platform/gyms/{id}` · `POST /platform/gyms/{id}/suspend|reactivate` · `GET /platform/gyms/{id}/subscription-history` · `GET|POST|PATCH /platform/plans` · `GET|PUT /platform/plans/{id}/features` · `GET /platform/features` · `POST /platform/gyms/{id}/subscription` (assign/change plan) · `POST|DELETE /platform/gyms/{id}/entitlement-overrides` · `GET /platform/invoices` · `GET /platform/activity` · `GET /platform/health` · `POST /platform/gyms/{id}/support-session`

**Gym setup (P3, P5)**
`GET|PATCH /gym/profile` · `GET|PATCH /gym/settings` · `GET|POST|PATCH /gym/branches` · `GET|POST|PATCH /gym/staff` · `GET|POST|PATCH /gym/roles` · `GET /gym/permissions` (catalog) · `GET /gym/subscription` (own plan, entitlements, usage) · `GET /gym/dashboard`

**Members, memberships, payments (P6)**
`GET|POST /gym/members` · `GET|PATCH|DELETE /gym/members/{id}` · `POST /gym/members/{id}/invite` · `GET /gym/members/{id}/timeline` · `GET|POST /gym/members/{id}/notes` · `GET|POST|PATCH /gym/membership-plans` · `POST /gym/members/{id}/subscriptions` · `POST /gym/member-subscriptions/{id}/freeze|unfreeze|cancel` · `POST /gym/members/{id}/renew` · `GET|POST /gym/payments` · `POST /gym/payments/{id}/void` · `GET /gym/payments/{id}/receipt` (PDF) · `GET|PUT /gym/reminder-rules` · `GET /me/membership` · `GET /me/payments`

**Trainers (P7)**
`GET|POST|PATCH /gym/trainers` · `POST /gym/trainers/{id}/assignments` · `DELETE /gym/trainer-assignments/{id}` · `GET /gym/trainer/dashboard` (current trainer)

**Workouts (P8)**
`GET /gym/exercises` (global + gym) · `POST|PATCH /gym/exercises` · `GET|POST /gym/workout-plans` · `POST /gym/workout-plans/{id}/duplicate|archive|publish` · `GET|PUT /gym/workout-plans/{id}/versions/{vid}` (full nested document) · `POST /gym/workout-assignments` (single or bulk, bulk needs `workouts.assign_bulk`) · `GET /me/workouts/today` · `GET /me/workouts/plan` · `POST /me/workout-logs` · `PATCH /me/workout-logs/{id}`

**Nutrition & metrics (P9)**
`GET /gym/foods` · `GET|POST /gym/nutrition-plans` · `GET|PUT /gym/nutrition-plans/{id}/versions/{vid}` · `POST /gym/nutrition-plans/{id}/publish` · `POST|PATCH|DELETE /gym/nutrition-meals/{id}/alternatives` · `GET|POST /gym/members/{id}/body-metrics` · `POST /gym/members/{id}/targets/calculate` (preview) · `PUT /gym/members/{id}/targets` · `GET /me/nutrition/today` · `PUT /me/nutrition/logs/{date}/meals/{meal_id}` (choose assigned/alternative, portion multiplier, mark complete → returns recalculated meal & day totals) · `GET|POST /me/body-metrics` · `GET /me/progress`

**AI (P10)**
`POST /gym/ai/workout-drafts` · `POST /gym/ai/nutrition-drafts` · `POST /gym/ai/meal-alternatives` · `GET /gym/ai/requests/{id}` (async status; result links to the draft plan version)

**Biometrics & attendance (P11–12)**
`GET|POST|PATCH /gym/devices` · `POST /gym/devices/{id}/rotate-credentials` · `GET /gym/devices/{id}/sync-logs` · `GET|POST /gym/enrollments` · `GET /gym/attendance` · `GET /gym/attendance/unmapped` · `POST /gym/attendance/unmapped/{id}/resolve` · `GET /gym/attendance/export` · `GET /gym/analytics/peak-hours` · `GET /me/attendance` · `GET /me/crowd-insights`
Ingestion: `POST /integrations/biometric/agents/events` (batch, agent credential), `POST /integrations/biometric/agents/heartbeat`, vendor-specific push paths (e.g. ADMS `GET|POST /iclock/cdata`, `/iclock/getrequest`) are added only for validated device families.

**Community (P13)**
`GET /gym/community/feed` · `POST|PATCH /gym/community/posts` · `POST|DELETE /gym/community/posts/{id}/reactions` · `GET|POST /gym/community/posts/{id}/comments` · `GET|POST|PATCH /gym/notices` · `POST /gym/notices/{id}/read` · `GET|POST|PATCH /gym/events` · `POST /gym/events/{id}/register` · `GET|POST|PATCH /gym/competitions` · `POST /gym/competitions/{id}/join` · `GET /gym/competitions/{id}/leaderboard` · `GET|POST /gym/achievements` · `POST /gym/achievements/{id}/approve|reject` · `POST /me/achievements/{id}/consent` · `GET /gym/birthdays?window=7`

**Leads (P14)**
`GET|POST|PATCH /gym/leads` · `GET /gym/leads/pipeline` · `POST /gym/leads/{id}/followups` · `POST /gym/leads/{id}/convert` · `GET /gym/leads/{id}/conversation` · `POST /gym/leads/{id}/messages` · `GET|PUT /gym/whatsapp/account` · `GET /gym/whatsapp/templates` (sync)
Webhook: `GET /integrations/whatsapp/webhook` (verify challenge), `POST` (signed events).

**Notifications (P15)**
`GET /me/notifications` · `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all` · `GET|PUT /me/notification-preferences` · `POST|DELETE /me/push-subscriptions` · `GET|PUT /gym/message-templates`

**Reports (P16)**
`GET /gym/reports/{report_key}` (JSON, paginated) · `POST /gym/reports/{report_key}/exports` (CSV/PDF async) · `GET /gym/report-exports/{id}` · `GET /platform/reports/{report_key}`

**Files (P3+)**
`POST /gym/files/upload-intents` (returns presigned PUT, size/type constraints) · `POST /gym/files/{id}/complete` · `GET /gym/files/{id}/url` (presigned GET after permission check)

## 9. WebSocket protocol

```
client → {"type":"auth","token":"<access_jwt>"}
server → {"type":"ready"}              | close 4401
server → {"type":"notification","data":{…}}
server → {"type":"attendance.checkin","data":{"branch_id":…,"count_today":…}}   (staff only, no member PII beyond display name)
client → {"type":"reauth","token":"…"} before expiry
```
