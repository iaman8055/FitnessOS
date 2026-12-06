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
`POST /auth/login` · `POST /auth/refresh` · `POST /auth/logout` · `POST /auth/logout-all` · `POST /auth/switch-tenant` · `GET /auth/me` (user, memberships, current permissions & entitlements) · `POST /auth/password/forgot` · `POST /auth/password/reset` · `POST /auth/password/change` · `POST /auth/invitations/preview` · `POST /auth/invitations/accept` (token in the JSON body, ADR-020) · `GET /auth/sessions` · `DELETE /auth/sessions/{id}`
`GET /gym/staff` · `GET /gym/staff/{id}` · `GET /gym/roles` · `GET /gym/permissions` · `GET|POST /gym/invitations` · `POST /gym/invitations/{id}/revoke` · `GET /gym/audit-logs`
`GET /auth/signup-config` · `POST /auth/register-gym` (self-serve signup with a trial; off unless `SELF_SIGNUP_ENABLED=true`, Q5).
Public self-registration: gym owners sign up via `POST /auth/register-gym` (creates trial gym, if the platform enables self-serve). Members are created by gyms and invited (no open member signup by default).

**Platform (P3, implemented)**
`GET /platform/dashboard` · `GET|POST /platform/gyms` (POST = onboarding: gym + Main branch + roles + owner invitation) · `GET|PATCH /platform/gyms/{id}` · `POST /platform/gyms/{id}/suspend|reactivate` (reason required) · `POST /platform/gyms/{id}/owner-invitations` · `POST /platform/gyms/{id}/support-session` (returns a token pair, ADR-022) · `GET /platform/activity`
**Gym (P3, implemented)** `GET /gym/profile` · `PUT /gym/profile/logo` · `GET|PATCH /gym/settings` · `GET|POST /gym/branches` · `GET|PATCH /gym/branches/{id}` · `POST /gym/files/upload-intents` · `POST /gym/files/{id}/complete` · `GET /gym/files/{id}/url`

**Platform billing (P4, implemented)** `GET /platform/features` · `GET|POST /platform/plans` · `GET|PATCH /platform/plans/{id}` · `PUT /platform/plans/{id}/features` · `POST /platform/plans/{id}/prices` · `POST /platform/plans/{id}/prices/{price_id}/deactivate` · `GET|POST /platform/gyms/{id}/subscription` · `POST /platform/gyms/{id}/subscription/cancel|resume` · `POST|DELETE /platform/gyms/{id}/entitlement-overrides` · `GET /platform/invoices` · `POST /platform/invoices/{id}/payments` (Idempotency-Key required) · `POST /platform/invoices/{id}/void` · `POST /platform/billing/run-lifecycle`
**Workouts (P8, implemented; all need the `workouts` plan feature)** `GET|POST /gym/exercises` · `PATCH /gym/exercises/{id}` (custom only) · `GET|POST /gym/workout-plans` · `GET|PATCH /gym/workout-plans/{id}` · `PUT|DELETE /gym/workout-plans/{id}/draft` · `POST /gym/workout-plans/{id}/publish|duplicate|archive|unarchive` · `GET /gym/workout-plans/{id}/versions/{vid}` · `GET|POST /gym/workout-assignments` (POST with several members needs `workouts.assign_bulk`) · `POST /gym/workout-assignments/{id}/end` · `GET /me/workouts/plan` · `GET|POST /me/workouts/logs` · `PUT /me/workouts/logs/{id}/sets` · `DELETE /me/workouts/logs/{id}/sets/{day_exercise_id}/{set_no}` · `POST /me/workouts/logs/{id}/complete|abandon`
**Attendance (P11, implemented)** Every plan (`attendance.read|record`): `GET /gym/attendance/today` · `GET /gym/attendance?from&to&branch_id&member_id&source&include_voided&page` · `POST /gym/attendance/check-ins` (front desk; warns when membership isn't active; `409 ALREADY_CHECKED_IN` inside the duplicate window) · `POST /gym/attendance/{id}/void` · `GET /me/attendance`. Needs `biometric_attendance`: `GET /gym/attendance/unmapped` · `POST /gym/attendance/unmapped/resolve` (map with consent, or ignore) · `GET|POST /gym/devices` · `PATCH /gym/devices/{id}` · `GET /gym/devices/{id}/sync-logs` · `GET|POST /gym/attendance-agents` · `PATCH /gym/attendance-agents/{id}` · `POST /gym/attendance-agents/{id}/rotate-credentials` (token shown once) · `GET /gym/attendance-agents/{id}/sync-logs` · `GET|POST /gym/enrollments` · `DELETE /gym/enrollments/{id}` (`devices.manage` for devices/agents). Ingestion: `POST /integrations/biometric/agents/events` (≤500 punches, `Authorization: Bearer fosa_…`, idempotent) · `POST /integrations/biometric/agents/heartbeat` · ADMS `GET|POST /iclock/cdata`, `GET /iclock/getrequest`, `POST /iclock/devicecmd` (plain text; serial + IP allow-list; ATTLOG only).
**AI drafts (P10, implemented; `ai_plans` feature + `ai.generate`; workout drafts also need `workouts`, nutrition drafts and swaps `nutrition`)** `GET /gym/ai/usage` · `POST /gym/ai/workout-drafts` · `POST /gym/ai/nutrition-drafts` · `POST /gym/ai/meal-alternatives` (all 202; poll the request) · `GET /gym/ai/requests?member_id=` · `GET /gym/ai/requests/{id}`. Monthly allowance: `ai_generations.monthly` (failed requests don't count); at most 3 open requests per user (`409 AI_BUSY`); `409 AI_UNAVAILABLE` when no provider is configured. Publishing an AI-assisted workout or nutrition plan needs `ai_reviewed: true` in the publish body (audited as `ai_plan.approved`). Member plan responses (`/me/workouts/plan`, `/me/nutrition/day`) include `plan_origin`.
**Nutrition & progress (P9, implemented)** Progress (every plan): `GET /gym/members/{id}/progress` (`progress.read`) · `PUT /gym/members/{id}/fitness-profile` · `POST /gym/members/{id}/body-metrics` · `DELETE /gym/members/{id}/body-metrics/{metric_id}` (`progress.record`) · `GET /me/progress` · `PUT /me/fitness-profile` · `POST /me/body-metrics` · `DELETE /me/body-metrics/{id}`. Needs the `nutrition` plan feature: `POST /gym/members/{id}/targets/calculate` (preview, `nutrition.read`) · `PUT /gym/members/{id}/targets` (`from_calculation` or manual, `nutrition.manage`) · `GET|POST /gym/foods` · `PATCH /gym/foods/{id}` (custom only) · `GET|POST /gym/nutrition-plans` · `GET|PATCH /gym/nutrition-plans/{id}` · `PUT|DELETE /gym/nutrition-plans/{id}/draft` (full document: meals → options (first = plan, rest = approved alternatives) → food items with grams) · `POST /gym/nutrition-plans/{id}/publish|duplicate|archive|unarchive` · `GET /gym/nutrition-plans/{id}/versions/{vid}` · `GET|POST /gym/nutrition-assignments` · `POST /gym/nutrition-assignments/{id}/end` · `POST /me/targets/estimate` · `GET /me/foods` · `GET /me/nutrition/day?date=` · `PUT|DELETE /me/nutrition/day/{date}/meals/{meal_id}` (choice planned/alternative/custom/skipped, portion 0.25–3; returns the recalculated day; today and the previous 7 days only)
**Trainers (P7, implemented)** `GET /gym/trainers` · `GET|PATCH /gym/trainers/{gym_user_id}` (PATCH: managers, or the trainer for themselves) · `POST /gym/trainers/{id}/assignments` · `POST /gym/trainer-assignments/{id}/end` · `GET|POST /gym/pt-sessions` · `PATCH /gym/pt-sessions/{id}` · trainer workspace: `GET /gym/trainer/dashboard` · `GET /gym/trainer/members` · `GET /gym/trainer/members/{id}` · `POST /gym/trainer/members/{id}/notes`. Member notes gain `visibility` (`staff` | `trainer`); member detail lists assigned trainers.
**Members & money (P6, implemented)** `GET|POST /gym/members` (filters: `q`, `status`, `branch_id`, `expiring_within_days`, `with_balance`) · `GET|PATCH|DELETE /gym/members/{id}` · `POST /gym/members/{id}/notes` · `POST /gym/members/{id}/invite` · `POST /gym/members/{id}/subscriptions` · `POST /gym/members/{id}/renew` (Idempotency-Key) · `GET|POST /gym/membership-plans` · `PATCH /gym/membership-plans/{id}` · `POST /gym/member-subscriptions/{id}/freeze|unfreeze|cancel` · `GET|PUT /gym/reminder-rules` · `GET|POST /gym/payments` (POST needs Idempotency-Key) · `POST /gym/payments/{id}/void` · `GET /gym/payments/{id}/receipt` (PDF) · `GET /gym/reports/payments|memberships?from&to` · `GET /me/membership` · `GET /me/payments` · `GET /me/payments/{id}/receipt` · `GET /me/notifications` · `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all`
**Gym management (P5, implemented)** `GET /gym/dashboard` (`dashboard.read`) · `PATCH /gym/profile` · `GET /gym/support-sessions` (`gym.manage`) · `PATCH /gym/staff/{id}` (roles, branch scope) · `POST /gym/staff/{id}/disable|enable` (`staff.manage`) · `POST /gym/roles` · `PATCH|DELETE /gym/roles/{id}` (`roles.manage`; create/edit also need the `custom_roles` feature)
**Gym billing (P4, implemented)** `GET /gym/subscription` (`billing.read`: plan, entitlements with usage, invoices). `GET /gym/audit-logs` now also needs the `audit_log` feature.

**Platform (P3–4, original plan)**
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

Phase 12 as built: `GET /gym/analytics/peak-hours?days=7|28|56|84|182&branch_id=` (`attendance.read` + `biometric_attendance` feature; whole days ending yesterday plus today so far; returns heatmap, by hour, by weekday, daily series, busiest/quietest slots, estimate method and plain-language notes) · `GET /me/crowd-insights` (member; relative crowd levels for the member's home branch today, "Live" only for in/out devices, `available: false` with a reason until there is enough history). Gym settings gain `attendance_assumed_visit_minutes` (15–240, default 60).

**Community (P13)**
`GET /gym/community/feed` · `POST|PATCH /gym/community/posts` · `POST|DELETE /gym/community/posts/{id}/reactions` · `GET|POST /gym/community/posts/{id}/comments` · `GET|POST|PATCH /gym/notices` · `POST /gym/notices/{id}/read` · `GET|POST|PATCH /gym/events` · `POST /gym/events/{id}/register` · `GET|POST|PATCH /gym/competitions` · `POST /gym/competitions/{id}/join` · `GET /gym/competitions/{id}/leaderboard` · `GET|POST /gym/achievements` · `POST /gym/achievements/{id}/approve|reject` · `POST /me/achievements/{id}/consent` · `GET /gym/birthdays?window=7`

Phase 13 as built (all need the `community` feature): staff `GET /gym/community/feed` · `POST|PATCH /gym/community/posts` · `POST /gym/community/posts/{id}/hide|restore` · `PUT /gym/community/posts/{id}/reaction` · `GET|POST /gym/community/posts/{id}/comments` · `DELETE /gym/community/comments/{id}` · `GET /gym/community/reports` · `POST /gym/community/reports/resolve` · `GET /gym/community/wall-of-fame` · `GET /gym/community/birthdays?days=` · `GET|POST /gym/notices` · `PATCH /gym/notices/{id}` · `POST /gym/notices/{id}/read` · `GET|POST /gym/events` · `GET|PATCH /gym/events/{id}` · `POST /gym/events/{id}/publish|cancel` · `GET|POST /gym/events/{id}/registrations` · `PATCH /gym/events/{id}/registrations/{rid}` · `GET|POST /gym/competitions` · `PATCH /gym/competitions/{id}` · `POST /gym/competitions/{id}/publish|cancel` · `GET /gym/competitions/{id}/leaderboard|participants|scores` · `POST /gym/competitions/{id}/scores` · `POST /gym/competitions/{id}/scores/{eid}/void` · `GET|POST /gym/achievements` · `POST /gym/achievements/{id}/review|remove`. Members: `GET /me/community/feed` · `PUT /me/community/posts/{id}/reaction` · `GET|POST /me/community/posts/{id}/comments` · `DELETE /me/community/comments/{id}` · `POST /me/community/reports` · `GET /me/community/wall-of-fame` · `GET /me/notices` · `POST /me/notices/{id}/read` · `GET /me/events` · `POST /me/events/{id}/register|cancel` · `GET /me/competitions` · `POST /me/competitions/{id}/join|leave` · `GET /me/competitions/{id}/leaderboard` · `GET|POST /me/achievements` · `POST /me/achievements/{id}/consent` · `GET|PATCH /me/privacy`. Permissions: `community.read` (Manager, Front desk, Trainer), `community.post` (Manager, Trainer), `community.manage` (Manager).

**Leads (P14)**
`GET|POST|PATCH /gym/leads` · `GET /gym/leads/pipeline` · `POST /gym/leads/{id}/followups` · `POST /gym/leads/{id}/convert` · `GET /gym/leads/{id}/conversation` · `POST /gym/leads/{id}/messages` · `GET|PUT /gym/whatsapp/account` · `GET /gym/whatsapp/templates` (sync)
Webhook: `GET /integrations/whatsapp/webhook` (verify challenge), `POST` (signed events).

Phase 14 as built: `GET|POST /gym/leads` (filters `q`, `status` (repeatable), `source`, `assigned_to`, `mine`, `due=overdue|today|none`, `branch_id`, paging) · `GET /gym/leads/pipeline?mine=` (columns + stats: open, due today, overdue, joined/lost/new this month, 90-day conversion, sources) · `GET /gym/leads/followups?window=due|week&mine=` · `GET /gym/leads/assignees` · `GET|PATCH /gym/leads/{id}` · `POST /gym/leads/{id}/notes` · `POST /gym/leads/{id}/followups` · `POST /gym/leads/{id}/followups/{fid}/complete|cancel` · `POST /gym/leads/{id}/convert` (member or `existing_member_id` + optional membership, payment, trainer; one transaction; replays when already converted) · `GET /gym/leads/{id}/conversation` · `POST /gym/leads/{id}/messages` (`text` or `template_name` + `language` + `params`). WhatsApp (`whatsapp` feature): `GET|PUT|DELETE /gym/whatsapp/account` · `GET /gym/whatsapp/templates?approved_only=` · `POST /gym/whatsapp/templates/sync` · `GET /gym/whatsapp/conversations` · `GET /gym/whatsapp/conversations/{id}` · `POST /gym/whatsapp/conversations/{id}/read|messages` · `POST /gym/whatsapp/simulate-inbound` (fake provider only). Webhook `GET|POST /integrations/whatsapp/webhook`: the GET echoes `hub.challenge` when `hub.verify_token` matches; the POST is 401 `BAD_SIGNATURE` unless `X-Hub-Signature-256` matches the app secret, and 503 when either secret isn't configured. Errors: `DUPLICATE_LEAD`, `EXISTING_MEMBER`, `LEAD_CONVERTED`, `LEAD_CLOSED`, `FOLLOWUP_CLOSED`, `WINDOW_CLOSED`, `CONSENT_REQUIRED`, `WHATSAPP_NOT_CONNECTED`, `WHATSAPP_NUMBER_TAKEN`, `WHATSAPP_ERROR`. Permissions: `leads.read`, `leads.manage`, `leads.convert`, `whatsapp.send` (Manager, Front desk), `whatsapp.manage` (Owner).

**Notifications (P15)**
`GET /me/notifications` · `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all` · `GET|PUT /me/notification-preferences` · `POST|DELETE /me/push-subscriptions` · `GET|PUT /gym/message-templates`

Phase 15 as built: `GET /me/notifications` (last 50 + unread count; `data.href` is where the item links) · `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all` · `GET|PUT /me/notification-preferences` (channels with availability + reason, per-type email/whatsapp/push states for the caller's audience, VAPID public key, device count; PUT takes `items: [{type, channel, enabled}]` and returns the new state) · `POST /me/push-subscriptions` (`endpoint`, `keys.p256dh`, `keys.auth`; 409 `PUSH_NOT_CONFIGURED` without VAPID keys; max 10 devices per person, oldest dropped) · `POST /me/push-subscriptions/unsubscribe`. Gym (`notifications.manage`, Owner + Manager): `GET /gym/message-templates` (catalog types with defaults, placeholders and overrides; approved WhatsApp templates; channel readiness) · `PUT|DELETE /gym/message-templates/{type}/{channel}` (channel `in_app|email|push|whatsapp`; 422 `VALIDATION_FAILED` on unknown placeholders, unapproved templates or a parameter-count mismatch; in-app can't be disabled) · `GET /gym/notification-deliveries?status=&channel=&type=&page=` · `GET /gym/notification-deliveries/stats` (last 24 h) · `POST /gym/notification-deliveries/{id}/retry` (failed or skipped only; 409 `DELIVERY_NOT_RETRYABLE`).

**Reports (P16)**
`GET /gym/reports/{report_key}` (JSON, paginated) · `POST /gym/reports/{report_key}/exports` (CSV/PDF async) · `GET /gym/report-exports/{id}` · `GET /platform/reports/{report_key}`

Phase 16 as built (ADR-040): `GET /gym/report-catalog` (reports with columns, filters + resolved options, availability, `can_export`, gym timezone) · `POST /gym/report-catalog/{key}/query` (body `params` (`from`, `to`, filter keys), `sort`, `desc`, `page`, `page_size` ≤ 200 → columns, page of rows, total, summary, currency, notes, `truncated`) · `POST /gym/report-catalog/{key}/exports` (same body + `format: csv|pdf` → 202 job; 409 `TOO_MANY_EXPORTS` past 3 in progress) · `GET /gym/report-exports` (yours, last 7 days) · `GET /gym/report-exports/{id}` (`download_url` when ready, valid 10 minutes). Platform: the same under `/platform/report-catalog…` and `/platform/report-exports…` (platform admins). Advanced reports return 403 `FEATURE_NOT_IN_PLAN` without `advanced_reports`; a branch filter outside the caller's branch scope is 403. Permissions: `reports.read` (view), `reports.export` (Owner, Manager). The Phase 6 `GET /gym/reports/payments|memberships` summaries are unchanged.

Phase 17 as built (ADR-041): `GET /me/pt-sessions` (member; `upcoming`: scheduled sessions not yet ended, up to 20, soonest first; `recent`: last 10 past or cancelled; each with trainer name, branch, start/end, status). `GET /auth/me` gains `gym.brand_color` (hex or null). Frontend-only routes: `/manifest.webmanifest`, `/sw.js` (service worker, `Service-Worker-Allowed: /`), `/pwa-icon/{192|512|maskable|apple|badge}`, `/offline`. The service worker never caches `/api/*`.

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
