# FitnessOS — Database Design

Status: **Phase 0 draft — awaiting approval.** Tables are created **in the phase that needs them** (column "Phase"), not all at once. Shapes may be refined when a phase starts; any refinement is recorded in [DECISIONS.md](DECISIONS.md) and the changelog.

---

## 1. Conventions

| Topic | Convention |
|---|---|
| Engine | PostgreSQL 16+, SQLAlchemy 2.x (typed `Mapped[]`), async driver `asyncpg`; Alembic for every schema change |
| Primary keys | `id uuid` (**UUIDv7**, generated app-side, so it's time-ordered and index-friendly) |
| Tenant column | `gym_id uuid NOT NULL` on every tenant-owned table, first column of most composite indexes |
| Tenant integrity | Parent tables carry `UNIQUE (gym_id, id)`; children reference `FOREIGN KEY (gym_id, member_id) REFERENCES members (gym_id, id)`, so cross-tenant references are impossible |
| RLS | `ENABLE` + `FORCE ROW LEVEL SECURITY` on every tenant table (policy template §2) |
| Timestamps | `created_at`, `updated_at timestamptz NOT NULL DEFAULT now()`; all instants stored UTC |
| Calendar dates | `date` columns (membership start/end, birthdays, plan days) interpreted in the **gym's timezone** (`gyms.timezone`, default `Asia/Kolkata`) |
| Actors | `created_by`, `updated_by` → `users.id` where useful |
| Soft delete | `deleted_at timestamptz NULL` on user-facing business records (members, plans, posts, leads). Unique indexes are partial `WHERE deleted_at IS NULL`. Money, attendance and audit rows are **never** deleted, only voided or reversed |
| Enums | `text` + `CHECK` constraint (easier to evolve than PG enums); Python `StrEnum` mirrors them |
| Money | `bigint` **minor units** (paise) + `currency char(3)`; never floats |
| Quantities | `numeric(10,2)` for weights/measurements and nutrition values |
| JSON | `jsonb` only for genuinely schemaless data (raw device payloads, provider responses, settings blobs validated by Pydantic) |
| Naming | snake_case, plural table names, constraint naming convention configured in SQLAlchemy `MetaData` so Alembic diffs are stable |
| Optimistic locking | `version int` on plans and settings that several people edit |

## 2. RLS policy template

```sql
ALTER TABLE members ENABLE ROW LEVEL SECURITY;
ALTER TABLE members FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON members
  USING      (gym_id = current_setting('app.gym_id', true)::uuid)
  WITH CHECK (gym_id = current_setting('app.gym_id', true)::uuid);
```
- `current_setting(..., true)` returns NULL when unset, so a missing context matches nothing (fail-closed).
- DB roles: `fitnessos_owner` (migrations, owns tables), `fitnessos_app` (runtime, RLS applies), `fitnessos_platform` (BYPASSRLS, used only by platform-scope code paths).
- Alembic helper `enable_tenant_rls(table)` keeps migrations consistent, and a test asserts that every table with a `gym_id` column has the policy.
- Platform-global tables (`users`, `saas_plans`, `features`, global `exercises`/`foods`) have no RLS policy for tenant scope but are writable only by platform code paths.

## 3. Entity catalog

Legend: **T** = tenant-scoped (has `gym_id` + RLS), **G** = global/platform.

### 3.1 Identity, access & tenancy (Phase 2–3)

| Table | Scope | Purpose / key columns |
|---|---|---|
| `users` | G | One human identity. `email citext UNIQUE NULL`, `phone UNIQUE NULL` (E.164; at least one required), `password_hash` (argon2id, nullable until invite accepted), `full_name`, `is_platform_admin bool`, `status`, `last_login_at`, `email_verified_at` |
| `gyms` | G* | The tenant. `name`, `slug UNIQUE`, `status`, `timezone`, `currency`, `country`, `logo_file_id`, `contact_*`, `settings jsonb` (validated), `owner_user_id`. *Platform-managed; tenant code reads its own row by id |
| `branches` | T | `name`, `code`, address, geo, `opening_hours jsonb`, `status`; `UNIQUE (gym_id, code)` |
| `gym_users` | T | **Tenant membership**: links `users` ↔ `gyms`. `user_id`, `kind ∈ {owner, staff, trainer, member}`, `status ∈ {invited, active, disabled}`, `branch_scope uuid[] NULL` (NULL = all branches); `UNIQUE (gym_id, user_id)` |
| `roles` | T | Gym roles. `name`, `is_system bool`, `template_key` (owner/manager/front_desk/trainer/member); system roles seeded per gym from templates |
| `role_permissions` | T | `(role_id, permission_key)`; permission keys are a code catalog |
| `gym_user_roles` | T | `(gym_user_id, role_id)` |
| `permission_catalog` | G | Synced from code at startup: `key`, `module`, `description` (lets the UI list permissions) |
| `refresh_tokens` | G | `user_id`, `gym_id NULL`, `family_id`, `token_hash UNIQUE` (SHA-256), `expires_at`, `revoked_at`, `replaced_by_id`, `ip`, `user_agent` (rotation + reuse detection) |
| `password_reset_tokens` / `invitations` | G / T | Single-use, hashed tokens with expiry |
| `support_sessions` | G | Platform admin → gym support access: `admin_user_id`, `gym_id`, `reason`, `mode (read/write)`, `expires_at` |
| `audit_logs` | T* | Append-only. `gym_id NULL` for platform events, `actor_user_id`, `action`, `entity_type`, `entity_id`, `changes jsonb` (redacted diff), `ip`, `request_id`. Insert-only grant for app role |

### 3.2 SaaS subscriptions & entitlements (Phase 4)

| Table | Scope | Purpose |
|---|---|---|
| `features` | G | Catalog: `key` (e.g. `nutrition`, `community`, `whatsapp`, `ai_plans`, `advanced_reports`), `kind ∈ {boolean, limit}`, `unit`, `description` |
| `saas_plans` | G | `name`, `code`, `status (draft/active/retired)`, `trial_days`, `sort_order`, `upgrade_to uuid[]`, `downgrade_rules jsonb` |
| `saas_plan_prices` | G | `plan_id`, `billing_interval (month/quarter/year)`, `amount_minor`, `currency`, `active` (prices can change without rewriting history) |
| `saas_plan_features` | G | `(plan_id, feature_key)`, `enabled`, `limit_value int NULL` (NULL = unlimited) |
| `gym_subscriptions` | G | `gym_id`, `plan_id`, `price_id`, `status ∈ {trialing, active, past_due, cancelled, expired}`, `current_period_start/end`, `trial_ends_at`, `cancel_at_period_end`, `provider_ref`. Partial unique: one non-terminal subscription per gym |
| `gym_entitlement_overrides` | G | Per-gym exceptions granted by the platform admin (`feature_key`, `enabled`, `limit_value`, `reason`, `expires_at`) |
| `gym_subscription_events` | G | Lifecycle history (created, trial_started, upgraded, renewed, payment_failed, suspended, …) |
| `platform_invoices` / `platform_payments` | G | SaaS billing records: invoice number (sequence), line items jsonb, totals, tax, status; payments with provider refs |
| `usage_counters` | G | Optional materialized counts (`gym_id`, `metric`, `value`, `period`) for limits that are expensive to count live (e.g. AI generations per month) |

*Effective entitlements* = plan features ⊕ active overrides, computed by `EntitlementService` and cached in Redis per gym (invalidated on change).

### 3.3 Members, memberships & payments (Phase 6)

| Table | Scope | Purpose |
|---|---|---|
| `members` | T | `gym_user_id UNIQUE NULL` (NULL until the member gets portal access), `member_code` (`UNIQUE (gym_id, member_code)`), `home_branch_id`, `first_name`, `last_name`, `phone`, `email`, `date_of_birth`, `sex` (for calculation equations; optional), `emergency_contact jsonb`, `joined_on`, `status` (derived cache: active/expired/frozen/none), `source_lead_id` |
| `member_profiles` | T | 1:1 fitness profile: `goals text[]`, `experience_level`, `height_cm`, `activity_level`, `dietary_preference`, `food_restrictions text[]`, `medical_notes_encrypted` (optional, consented), `consents jsonb` |
| `member_privacy_settings` | T | `show_birthday`, `show_in_leaderboards`, `show_achievements`, `allow_progress_photos_public` (default false) |
| `member_notes` | T | `member_id`, `author_id`, `visibility (staff/trainer)`, `body` |
| `membership_plans` | T | Gym's plans: `name`, `duration_value`+`duration_unit` (days/months), `price_minor`, `registration_fee_minor`, `discount jsonb`, `freeze_policy jsonb` (max days, max times), `includes_pt bool`, `pt_sessions int`, `services text[]`, `grace_days`, `status` |
| `membership_plan_branches` | T | Branch availability |
| `member_subscriptions` | T | One membership term: `member_id`, `plan_id`, **snapshot** of plan terms (price, duration, freeze policy) at purchase, `start_date`, `end_date`, `status ∈ {pending, active, frozen, grace, expired, cancelled}`, `renewed_from_id`, `amount_due_minor`, `discount_minor` |
| `membership_freezes` | T | `subscription_id`, `start_date`, `end_date`, `reason`, `approved_by`; end_date extension computed from it |
| `membership_status_history` | T | State machine transitions with actor + reason |
| `payments` | T | `member_id`, `amount_minor`, `method (cash/upi/card/bank/gateway)`, `paid_at`, `reference`, `status (recorded/void/refunded)`, `receipt_no` (per-gym sequence), `idempotency_key UNIQUE(gym_id, key)` |
| `payment_allocations` | T | `payment_id` → `member_subscription_id`, `amount_minor` (supports partial payments and one payment covering several items) |
| `reminder_rules` | T | Configurable reminder offsets (−7, −3, −1, 0, +N days), channel set, template ref |
| `gym_sequences` | T | Per-gym counters for receipt/invoice/member codes (`SELECT … FOR UPDATE`) |

Outstanding balance = `amount_due − Σ allocations (non-void)`. Computed in queries/views, never stored as an editable field.

### 3.4 Trainers (Phase 7)

| Table | Scope | Purpose |
|---|---|---|
| `trainers` | T | `gym_user_id UNIQUE`, `bio`, `specializations text[]`, `certifications jsonb`, `branch_ids uuid[]`, `status` |
| `trainer_assignments` | T | `trainer_id`, `member_id`, `role (primary/secondary)`, `starts_on`, `ends_on NULL`; partial unique: one active primary per member |
| `trainer_sessions` | T | Optional PT schedule: `trainer_id`, `member_id`, `starts_at`, `ends_at`, `status` (Phase 7, only if schedule is in scope) |

### 3.5 Workouts (Phase 8)

| Table | Scope | Purpose |
|---|---|---|
| `exercises` | G/T | `gym_id NULL` = platform library; gym rows = custom. `name`, `primary_muscle`, `secondary_muscles text[]`, `equipment text[]`, `difficulty`, `type (strength/cardio/mobility/…)`, `instructions text[]`, `media_file_ids uuid[]`, `video_url`. RLS policy: `gym_id IS NULL OR gym_id = ctx` for read |
| `exercise_alternatives` | G/T | `(exercise_id, alternative_id, reason)` |
| `workout_plans` | T | Logical plan: `name`, `goal`, `description`, `kind (template/member)`, `member_id NULL`, `current_version_id`, `status (draft/published/archived)`, `origin (manual/ai_assisted)` |
| `workout_plan_versions` | T | **Immutable once published**: `version_no`, `weeks`, `split_name`, `start_date`, `end_date`, `author_id`, `approved_by`, `approved_at`, `published_at`, `ai_request_id NULL`, `change_note` |
| `workout_days` | T | `version_id`, `day_index`, `title` (e.g. "Push"), `weekday NULL`, `est_duration_min`, `notes` |
| `workout_day_exercises` | T | `day_id`, `exercise_id`, `position`, `sets`, `reps` (text range "8-10"), `load jsonb` (kg / %1RM / RPE), `rest_sec`, `tempo`, `notes`, `alternative_exercise_ids uuid[]` |
| `workout_assignments` | T | `plan_id`, `version_id`, `member_id`, `assigned_by`, `starts_on`, `ends_on`, `status`; history kept (never overwritten) |
| `workout_logs` | T | Member session: `assignment_id`, `day_id`, `performed_on`, `started_at`, `completed_at`, `status`, `perceived_effort` |
| `workout_set_logs` | T | `log_id`, `day_exercise_id`, `exercise_id` (actual, may be alternative), `set_no`, `reps`, `weight`, `completed bool` |

### 3.6 Nutrition & body metrics (Phase 9)

| Table | Scope | Purpose |
|---|---|---|
| `foods` | G/T | Food database (global seed + gym custom): `name`, `category`, `serving_unit`, `serving_qty`, per-100g/per-serving `kcal, protein_g, carbs_g, fat_g, fiber_g`, `diet_tags text[]` (veg, vegan, jain, egg, non-veg), `allergens text[]`, `source` |
| `food_portions` | G/T | Named portions (1 roti = 40 g, 1 katori = 150 g) |
| `nutrition_plans` | T | Like workout plans: `member_id`, `goal`, `current_version_id`, `status`, `origin` |
| `nutrition_plan_versions` | T | Immutable once published: `kcal_target`, `protein_g`, `carbs_g`, `fat_g`, `fiber_g NULL`, `author_id`, `approved_by`, `published_at`, `ai_request_id NULL`, `calc_snapshot jsonb` (inputs/outputs of the calculation service at the time) |
| `nutrition_meals` | T | `version_id`, `name` (Breakfast…), `time_of_day`, `position` |
| `nutrition_meal_items` | T | `meal_id`, `food_id`, `quantity`, `unit`, `portion_id NULL`, snapshot macros |
| `nutrition_meal_alternatives` | T | An approved alternative **option** for a meal (a whole set of items, e.g. "Besan chilla with paneer"): `meal_id`, `label`, `status (approved/removed)`, `approved_by` |
| `nutrition_alternative_items` | T | Items of an alternative option |
| `nutrition_logs` | T | Daily member tracking: `member_id`, `log_date`, `version_id`; `UNIQUE (gym_id, member_id, log_date)` |
| `nutrition_log_meals` | T | `log_id`, `meal_id`, `choice (assigned/alternative/custom/skipped)`, `alternative_id NULL`, `portion_multiplier`, `completed_at`, computed totals |
| `nutrition_log_items` | T | Actual items eaten when changed from plan (preserves the original plan untouched) |
| `body_metrics` | T | `member_id`, `measured_at`, `weight_kg`, `height_cm`, `body_fat_pct NULL`, `waist_cm`, `hip_cm`, `chest_cm`, `arm_cm`, `thigh_cm`, `recorded_by`, `source (member/trainer/device)` |
| `progress_photos` | T | `member_id`, `file_id`, `taken_on`, `visibility (private/trainer)`; **never** public without explicit per-photo consent |
| `nutrition_targets` | T | Current estimated targets per member (`calc_method`, inputs, outputs, `overridden_by_trainer bool`) |

### 3.7 AI personalization (Phase 10)

| Table | Scope | Purpose |
|---|---|---|
| `ai_prompt_templates` | G | `key`, `version`, `checksum`, `active` (template body lives in repo files) |
| `ai_generation_requests` | T | `kind (workout/nutrition/alternatives)`, `member_id`, `requested_by`, `template_id`, `provider`, `model`, `status`, `input_redacted jsonb`, `output jsonb`, `tokens_in`, `tokens_out`, `latency_ms`, `error`, `created_plan_version_id` |

### 3.8 Biometric attendance & analytics (Phase 11–12)

| Table | Scope | Purpose |
|---|---|---|
| `biometric_devices` | T | `branch_id`, `name`, `manufacturer`, `model`, `firmware`, `serial_no` (`UNIQUE` globally for push routing), `connection_method (adms_push/agent/vendor_api)`, `status`, `last_seen_at`, `last_sync_at`, `settings jsonb`, `direction_mode (entry_only/in_out)` |
| `device_credentials` | T | `device_id`, `token_hash`, encrypted secrets (AES-GCM, key from env), `rotated_at` |
| `integration_agents` | T | Local agents: `branch_id`, `name`, `version`, `credential_hash`, `last_heartbeat_at` |
| `biometric_enrollments` | T | `device_id NULL` (NULL = gym-wide ref), `device_user_ref`, `member_id`; `UNIQUE (gym_id, device_id, device_user_ref)` |
| `raw_attendance_events` | T | **Append-only, range-partitioned by month on `received_at`**: `device_id`, `device_user_ref`, `punched_at`, `direction NULL`, `verify_mode`, `payload jsonb`, `processed_at`, `processing_status (pending/processed/duplicate/unmapped/invalid)`; `UNIQUE (gym_id, device_id, device_user_ref, punched_at, received_at month)` for idempotency |
| `attendance_records` | T | Processed visits: `member_id`, `branch_id`, `check_in_at`, `check_out_at NULL`, `source_event_ids uuid[]`, `local_date`; index `(gym_id, branch_id, check_in_at)` |
| `device_sync_logs` | T | `device_id/agent_id`, `started_at`, `finished_at`, `events_received`, `status`, `error` |
| `attendance_daily_stats` | T | Built in Phase 12 (ADR-036). `(gym_id, branch_id, local_date)`: check-ins, unique members, visits with check-out, measured minutes; rebuilt from `attendance_records` |
| `attendance_hourly_stats` | T | `(gym_id, branch_id, local_date, hour)`: check-ins, unique members, `present_est` (visits overlapping the hour; assumed visit length when there is no check-out), `present_measured`; rebuilt from `attendance_records` |

Retention: raw events kept for `gyms.settings.raw_event_retention_days` (default 180). Monthly partitions make purges cheap (`DROP PARTITION`).

### 3.9 Community, events, competitions (Phase 13)

As built (ADR-037): `community_posts` kinds are announcement/trainer_post/achievement/event/competition with `ref_type/ref_id` for system posts; reactions and comments reference `gym_user_id`; reports live in `content_reports`; `competitions.metric` is attendance_days/workout_sessions/manual with `aggregation`; scores are computed, not stored on participants; `achievements` use `approval_status` + `consent_at` + `withdrawn_at`; `member_privacy_settings` holds `show_birthday` (default false) and `show_in_leaderboards` (default true); `birthday_greetings` is deferred to Phase 15.

| Table | Scope | Purpose |
|---|---|---|
| `community_posts` | T | `type (announcement/achievement/event/competition/notice/trainer_post/birthday)`, `author_id`, `body`, `media_file_ids`, `ref_type/ref_id`, `visibility`, `status (draft/published/hidden)`, `published_at`, `allow_comments` |
| `post_reactions` | T | `(post_id, user_id, reaction)` unique |
| `post_comments` | T | `post_id`, `author_id`, `body`, `status` (moderation) |
| `notices` | T | `title`, `body`, `category`, `priority`, `branch_ids`, `publish_at`, `expires_at`, `author_id`, `attachment_file_ids`, `notify bool` |
| `notice_reads` | T | `(notice_id, user_id, read_at)` |
| `events` | T | `name`, `description`, `branch_id`, `starts_at`, `ends_at`, `location`, `capacity`, `eligibility jsonb`, `registration_opens/closes`, `status` |
| `event_registrations` | T | `(event_id, member_id)` unique, `status (registered/waitlisted/cancelled/attended)` |
| `competitions` | T | `title`, `rules`, `metric (attendance_count/workout_completions/manual_score/…)`, `starts_on`, `ends_on`, `eligibility`, `status`, `scoring jsonb` |
| `competition_participants` | T | `(competition_id, member_id)` unique, `score`, `rank`, `status` |
| `competition_score_entries` | T | Audited score submissions (for manual metrics), `entered_by`, `verified_by` |
| `achievements` | T | `member_id`, `name`, `category`, `description`, `achieved_on`, `media_file_id`, `published_by`, `visibility`, `approval_status (pending/approved/rejected)`, `member_consent_at` (required before public display of sensitive content) |
| `birthday_greetings` | T | Templates + sent log |

### 3.10 Leads & WhatsApp (Phase 14)

As built (ADR-038, migration `0014`): `leads` adds `interested_plan_id`, `next_followup_at` (earliest open follow-up), `last_contacted_at`, `visit_at`, `converted_at`, `whatsapp_opt_out_at`, and a check that `status = 'converted'` iff `converted_member_id` is set. `lead_followups` adds `note`, `done_by` and `cancelled_at` (partial index on open follow-ups). `lead_activities` is `(lead_id, kind, body, data jsonb, actor_user_id)`. `whatsapp_accounts` is one row per gym (`UNIQUE (gym_id)`; `access_token_enc` is Fernet ciphertext, `token_hint` is the last 4 characters). `phone_number_id` is indexed rather than unique, because live routing uniqueness lives in the global `integration_credentials` table (new kind `whatsapp_phone`, key `wa:<phone_number_id>`). `whatsapp_templates` has `UNIQUE (gym_id, name, language)`, plus `body` and `param_count`. `whatsapp_conversations` has `UNIQUE (gym_id, contact_phone)`, `unread_count`, `last_message_preview` and `opted_out_at`. `whatsapp_messages` has a partial `UNIQUE (gym_id, wamid)`, statuses received/queued/sent/delivered/read/failed, and `template_name`. All tenant tables use FORCE RLS.

| Table | Scope | Purpose |
|---|---|---|
| `leads` | T | `name`, `phone`, `email`, `source`, `interest`, `preferred_duration`, `branch_id`, `assigned_to`, `status (new/contacted/visit_scheduled/interested/follow_up/converted/lost)`, `lost_reason`, `converted_member_id`, `whatsapp_opt_in_at` |
| `lead_followups` | T | `lead_id`, `due_at`, `done_at`, `channel`, `outcome`, `assigned_to` |
| `lead_activities` | T | Status changes + notes timeline |
| `whatsapp_accounts` | T | `waba_id`, `phone_number_id UNIQUE`, `display_phone`, encrypted access token, `status` |
| `whatsapp_templates` | T | Synced approved templates (`name`, `language`, `category`, `status`) |
| `whatsapp_conversations` / `whatsapp_messages` | T | `contact_phone`, `lead_id/member_id`, `direction`, `wamid UNIQUE`, `type`, `body`, `status (sent/delivered/read/failed)`, `last_inbound_at` (24 h service window) |

### 3.11 Notifications, files, outbox (Phase 6 minimal → 15)

As built (ADR-039, migration `0015`): `notification_preferences` has `UNIQUE (gym_id, user_id, type, channel)` and covers external channels only (in-app is always on). `notification_deliveries` has `UNIQUE (gym_id, notification_id, channel)`, statuses queued/sending/sent/delivered/read/failed/skipped, `next_attempt_at`, `claimed_at`, a masked `recipient`, and a partial index on queued rows by `next_attempt_at`. `push_subscriptions` is unique on `(gym_id, endpoint_hash)` (SHA-256 of the endpoint) and has `last_success_at`. `message_templates` has `UNIQUE (gym_id, type, channel)`, `enabled`, `subject`, `body`, and for WhatsApp `wa_template_name`, `wa_language` and `wa_params` (catalog variable per `{{n}}`). `notices.notified_at` and `lead_followups.notified_at` record scheduler runs. All new tables use FORCE RLS. `outbox_events` was not needed: deliveries are their own outbox.

| Table | Scope | Purpose |
|---|---|---|
| `notifications` | T | In-app: `user_id`, `type`, `title`, `body`, `data jsonb`, `read_at` |
| `notification_preferences` | T | `(user_id, type, channel) → enabled` |
| `notification_deliveries` | T | Per channel attempt: `notification_id`, `channel`, `status (queued/sent/delivered/failed)`, `attempts`, `provider_ref`, `last_error` |
| `push_subscriptions` | T | Web Push endpoint + keys per device |
| `message_templates` | T | Gym-editable templates per type/channel |
| `files` | T | `owner_type`, `owner_id`, `object_key`, `content_type`, `size`, `checksum`, `uploaded_by`, `status (pending/ready)`, `visibility` |
| `outbox_events` | T* | `gym_id`, `event_type`, `payload`, `created_at`, `claimed_at`, `processed_at`, `attempts` |
| `report_exports` | T* | `scope (gym/platform)`, `report_key`, `format (csv/pdf)`, `params jsonb`, `sort`, `branch_scope`, `status (queued/running/ready/failed/expired)`, `row_count`, `object_key`, `size_bytes`, `error`, `requested_by`, `expires_at`. As built (ADR-040, migration `0016`): `gym_id` is NULL for platform exports (check `(scope = 'gym') = (gym_id IS NOT NULL)`), so the tenant policy never matches them; files live in object storage, not `files`. |

Phase 17 (ADR-041) adds no tables or migration. The member offline copy is client-side only (localStorage); the server stores nothing new.

## 4. ERD (core relationships)

Split into domains for readability. `gym_id` is implied on every tenant table.

```mermaid
erDiagram
  USERS ||--o{ GYM_USERS : "belongs to gyms via"
  GYMS ||--o{ GYM_USERS : has
  GYMS ||--o{ BRANCHES : has
  GYMS ||--o{ ROLES : defines
  ROLES ||--o{ ROLE_PERMISSIONS : grants
  GYM_USERS }o--o{ ROLES : "gym_user_roles"
  USERS ||--o{ REFRESH_TOKENS : has
  GYMS ||--o{ GYM_SUBSCRIPTIONS : has
  SAAS_PLANS ||--o{ GYM_SUBSCRIPTIONS : "subscribed as"
  SAAS_PLANS ||--o{ SAAS_PLAN_FEATURES : includes
  FEATURES ||--o{ SAAS_PLAN_FEATURES : "configured in"
  SAAS_PLANS ||--o{ SAAS_PLAN_PRICES : "priced by"
  GYMS ||--o{ GYM_ENTITLEMENT_OVERRIDES : has
  GYMS ||--o{ PLATFORM_INVOICES : billed
```

```mermaid
erDiagram
  GYM_USERS ||--o| MEMBERS : "portal account of"
  GYM_USERS ||--o| TRAINERS : "is"
  MEMBERS ||--|| MEMBER_PROFILES : has
  MEMBERS ||--o{ MEMBER_SUBSCRIPTIONS : holds
  MEMBERSHIP_PLANS ||--o{ MEMBER_SUBSCRIPTIONS : "purchased as"
  MEMBER_SUBSCRIPTIONS ||--o{ MEMBERSHIP_FREEZES : has
  MEMBERS ||--o{ PAYMENTS : makes
  PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : "split into"
  MEMBER_SUBSCRIPTIONS ||--o{ PAYMENT_ALLOCATIONS : "paid by"
  TRAINERS ||--o{ TRAINER_ASSIGNMENTS : has
  MEMBERS ||--o{ TRAINER_ASSIGNMENTS : "assigned in"
  LEADS |o--o| MEMBERS : "converts to"
  BRANCHES ||--o{ MEMBERS : "home branch"
```

```mermaid
erDiagram
  WORKOUT_PLANS ||--o{ WORKOUT_PLAN_VERSIONS : versions
  WORKOUT_PLAN_VERSIONS ||--o{ WORKOUT_DAYS : has
  WORKOUT_DAYS ||--o{ WORKOUT_DAY_EXERCISES : has
  EXERCISES ||--o{ WORKOUT_DAY_EXERCISES : "used in"
  EXERCISES ||--o{ EXERCISE_ALTERNATIVES : "has alt"
  MEMBERS ||--o{ WORKOUT_ASSIGNMENTS : receives
  WORKOUT_PLAN_VERSIONS ||--o{ WORKOUT_ASSIGNMENTS : "assigned as"
  WORKOUT_ASSIGNMENTS ||--o{ WORKOUT_LOGS : tracked
  WORKOUT_LOGS ||--o{ WORKOUT_SET_LOGS : has
  NUTRITION_PLANS ||--o{ NUTRITION_PLAN_VERSIONS : versions
  NUTRITION_PLAN_VERSIONS ||--o{ NUTRITION_MEALS : has
  NUTRITION_MEALS ||--o{ NUTRITION_MEAL_ITEMS : has
  NUTRITION_MEALS ||--o{ NUTRITION_MEAL_ALTERNATIVES : "approved alts"
  FOODS ||--o{ NUTRITION_MEAL_ITEMS : "used in"
  MEMBERS ||--o{ NUTRITION_LOGS : tracks
  NUTRITION_LOGS ||--o{ NUTRITION_LOG_MEALS : has
  MEMBERS ||--o{ BODY_METRICS : records
  AI_GENERATION_REQUESTS |o--o| WORKOUT_PLAN_VERSIONS : drafted
  AI_GENERATION_REQUESTS |o--o| NUTRITION_PLAN_VERSIONS : drafted
```

```mermaid
erDiagram
  BRANCHES ||--o{ BIOMETRIC_DEVICES : has
  BIOMETRIC_DEVICES ||--o{ RAW_ATTENDANCE_EVENTS : emits
  BIOMETRIC_DEVICES ||--o{ BIOMETRIC_ENROLLMENTS : maps
  MEMBERS ||--o{ BIOMETRIC_ENROLLMENTS : "enrolled as"
  MEMBERS ||--o{ ATTENDANCE_RECORDS : has
  RAW_ATTENDANCE_EVENTS }o--o| ATTENDANCE_RECORDS : "processed into"
  BIOMETRIC_DEVICES ||--o{ DEVICE_SYNC_LOGS : logs
  BRANCHES ||--o{ ATTENDANCE_HOURLY_STATS : aggregates
  COMMUNITY_POSTS ||--o{ POST_REACTIONS : has
  COMMUNITY_POSTS ||--o{ POST_COMMENTS : has
  EVENTS ||--o{ EVENT_REGISTRATIONS : has
  COMPETITIONS ||--o{ COMPETITION_PARTICIPANTS : has
  MEMBERS ||--o{ ACHIEVEMENTS : earns
  NOTICES ||--o{ NOTICE_READS : read
  LEADS ||--o{ LEAD_FOLLOWUPS : has
  LEADS ||--o{ WHATSAPP_CONVERSATIONS : linked
  WHATSAPP_CONVERSATIONS ||--o{ WHATSAPP_MESSAGES : has
  USERS ||--o{ NOTIFICATIONS : receives
  NOTIFICATIONS ||--o{ NOTIFICATION_DELIVERIES : "delivered via"
```

## 5. Key relationships explained

- **User vs gym_user vs member/trainer.** `users` is *who you are* (login identity). `gym_users` is *your membership in a gym* with a kind and roles. `members` / `trainers` hold *domain data* for that gym. A walk-in member may exist as a `members` row before getting a portal login (`gym_user_id NULL`). Inviting them creates `users` + `gym_users` and links them.
- **Plans vs versions vs assignments.** Editing a published plan creates a new version, so a member's history always points to exactly what they were given. Assignments reference a version.
- **Membership plan vs member subscription.** The subscription snapshots the plan's price/duration/freeze policy, so editing a plan never rewrites past contracts or revenue.
- **Payments vs allocations.** Supports partial payments, overpayments held as credit (later), and one payment covering registration fee + term.
- **Raw events vs attendance.** Raw events are evidence (immutable). Attendance records are derived and can be re-derived if mapping or dedupe rules change.

## 6. Indexing strategy (highlights)

- Every tenant table: leading `gym_id` in its main access indexes, e.g. `members (gym_id, status)`, `members (gym_id, lower(last_name), lower(first_name))`, trigram index on name/phone for search (`pg_trgm`).
- `member_subscriptions (gym_id, end_date) WHERE status IN ('active','grace')` for expiry scans.
- `attendance_records (gym_id, branch_id, check_in_at)`, `(gym_id, member_id, check_in_at DESC)`.
- `raw_attendance_events (gym_id, processing_status) WHERE processing_status = 'pending'`.
- `notifications (gym_id, user_id, read_at NULLS FIRST, created_at DESC)`.
- Partial unique indexes ignore soft-deleted rows.

## 7. Transactions & integrity

- One transaction per command (service method). Money operations (`record_payment`, `renew_membership`) lock the subscription row (`SELECT … FOR UPDATE`) and the per-gym sequence row.
- `CHECK` constraints: `end_date >= start_date`, `amount_minor >= 0`, `sets > 0`, macros ≥ 0, `email IS NOT NULL OR phone IS NOT NULL`.
- Idempotency keys on payment creation and on device ingestion.
- Usage limits are checked inside the same transaction as the create, with `SELECT count(*)` under an advisory lock per `(gym, metric)` to avoid races at the limit.

## 8. Seed data

- **All environments:** feature catalog, permission catalog, role templates, global exercise library, global food database (sources documented, e.g. IFCT 2017 for Indian foods, licensing to be checked).
- **Development only** (`ENVIRONMENT=development`, `make seed-demo`): demo platform admin, 2 demo gyms with members, plans and attendance. The command refuses to run in production.
