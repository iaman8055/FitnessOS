# Changelog

All notable changes to FitnessOS are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/), grouped by phase.

## [Unreleased]

### Phase 17 — Member PWA (2026-12-11)
**Backend**
- `GET /me/pt-sessions`: a member's upcoming and recent PT sessions (read-only).
- `GET /auth/me` returns the gym's `brand_color`.

**Frontend**
- Web app manifest (`/manifest.webmanifest`) with generated icons (192, 512, maskable, Apple touch, badge), shortcuts (Train, Meals, Progress) and standalone display opening at `/m`.
- Service worker served from `/sw.js`, versioned by the build id (`APP_BUILD_ID`, else a timestamp): cache-first static assets, network-first member pages with a 4 s timeout and an offline page, never `/api`. It warms the member pages after sign-in and keeps the Phase 15 push handlers (ADR-041).
- Offline mode: the member app opens without a connection from a per-member saved copy (today's workout, meal days, membership, updates, PT sessions, attendance), with an offline banner; the copy is replaced on another sign-in, deleted on sign-out, and expires after 14 days. Actions fail at once while offline; nothing is queued (ADR-010).
- Update flow: an "Update available" toast in the member app and the consoles reloads into the new version.
- Install card (Chromium install prompt; iOS "Add to Home Screen" steps) and a push permission prompt on the member home, each with a 14-day snooze.
- Member home shows upcoming PT sessions.
- Mobile polish: safe-area insets for the header, bottom nav and toasts, `viewport-fit=cover`, iOS standalone status bar, and the gym brand colour as the member accent when it's light enough (KI-18).

**Not done:** tests and the roadmap exit criteria (Lighthouse PWA checks; install on Android Chrome and iOS Safari), by request (KI-7); the limits in KI-32.

### Phase 16 — Reporting & analytics (2026-12-10)
**Backend**
- Migration `0016`: `report_exports` (tenant RLS; platform exports have a NULL `gym_id`) (ADR-040).
- Report framework (`app/modules/reports`): reports are code definitions with typed columns, declared filters (date range, branch, select, plan, staff) and a runner that reads the source tables. One result feeds the on-screen table (sorted and paged), CSV and PDF, so all three agree. Branch-scoped staff only ever see their branches; dates are the gym's local days.
- 12 gym reports: Payments, Outstanding dues, Memberships sold, Expiring memberships, Member list (all plans), and Revenue by plan, Renewal rate, Members not visiting, Daily attendance, Trainer activity, Enquiries by source, Follow-up performance (the `advanced_reports` plan feature).
- 4 platform reports: Gyms, Growth by month, Invoices, Payments received (platform role, KI-13 convention: the queries live in `platform_admin/reports.py`).
- Exports: CSV (UTF-8 with BOM, formula-injection safe) and PDF (ReportLab, landscape, summary + table, first 2,000 rows), built by a Celery job on the `reports` queue, stored in object storage and downloaded through a 10-minute signed link for 24 hours. At most 3 exports in progress per person. A 5-minute housekeeping task re-sends lost jobs, fails stuck ones and deletes expired files.
- New permission `reports.export` (Owner, Manager). Object storage gains a server-side `put`.

**Frontend**
- Gym → Reports and Platform → Reports: catalog by category (advanced reports show a lock when the plan lacks them), report page with filters and date presets, summary figures, sortable paged table, CSV/PDF export and a Downloads panel that updates while exports are prepared.

**Not done:** tests (by request, KI-7), including the roadmap exit criterion "report totals cross-checked against source tables"; the limits in KI-31.

### Phase 15 — Notifications (2026-12-09)
**Backend**
- Migration `0015`: `notification_preferences`, `notification_deliveries`, `push_subscriptions`, `message_templates` (all RLS); `notices.notified_at`, `lead_followups.notified_at` (ADR-039).
- Notification catalog of 10 types (member: renewal reminders, payment receipts, new workout/meal plans, event waitlist promotion, Wall of Fame consent requests, important notices; staff: due enquiry follow-ups, WhatsApp messages from an owned enquiry, AI drafts ready/failed), each with default wording, placeholders and default channels.
- `notify()` writes the in-app notification and, in the same transaction, queues one delivery per external channel (email, WhatsApp, Web Push) the person wants and the gym allows. Dedupe keys make re-runs safe.
- Dispatcher (Celery beat, every 20 s, `notifications` queue): claims due deliveries with `SKIP LOCKED`, sends outside the transaction, retries with backoff (1 min → 6 h, `NOTIFICATION_MAX_ATTEMPTS`), and records `failed` or `skipped` with a reason. Rows stuck in `sending` are reclaimed. WhatsApp receipts advance the delivery status; dead push endpoints are removed.
- Scheduler (every minute): important notices when they go live (members in the notice's branches) and follow-up reminders 5 minutes before they are due.
- Producers wired: renewal reminders (now through the catalog), payments, workout and nutrition assignment, waitlist promotion, staff-created achievements, inbound WhatsApp on an owned enquiry, AI draft finish/fail.
- APIs: `/me/notification-preferences`, `/me/push-subscriptions`, `/gym/message-templates`, `/gym/notification-deliveries` (+ stats, retry). New permission `notifications.manage` (Owner, Manager).
- Web Push via `pywebpush` (VAPID). New settings `WEBPUSH_VAPID_PUBLIC_KEY`, `WEBPUSH_VAPID_PRIVATE_KEY`, `WEBPUSH_SUBJECT`, `NOTIFICATION_MAX_ATTEMPTS`; `python -m app.scripts.generate_vapid_keys`.

**Frontend**
- Notification bell in the gym and trainer consoles; a Notifications page with the full list and channel preferences (`/gym/notifications`, `/trainer/notifications`).
- Gym → Messages: per-type template editor (in-app, email, push on/off, WhatsApp template + placeholder mapping) and a delivery log with 24 h stats, filters and retry.
- Member app: Updates are clickable (open the related page, mark read); Profile gets notification settings with push enable/disable for this device. Service worker `public/sw.js` shows pushes and opens their link.

**Not done:** tests (by request, KI-7); the limits in KI-30.

### Phase 14 — WhatsApp leads & CRM (2026-12-08)
**Backend**
- Migration `0014`: `leads`, `lead_followups`, `lead_activities`, `whatsapp_accounts`, `whatsapp_templates`, `whatsapp_conversations`, `whatsapp_messages` (all RLS); `integration_credentials` accepts kind `whatsapp_phone` (ADR-038).
- Enquiry CRM: pipeline with stats (open, due today, overdue, joined/lost this month, 90-day conversion, sources), list filters, owners, follow-ups (schedule, complete with outcome + next follow-up, cancel), notes and an activity timeline, lost reasons, duplicate detection against open enquiries and members.
- Conversion: one transaction creates (or links) the member, sells the membership, records the payment and assigns a trainer; replays if repeated. Member, membership, payment and trainer services now expose session-taking `*_in` helpers for this.
- WhatsApp Cloud API: `WhatsAppClient` interface with `meta` (Graph API) and `fake` adapters; encrypted access tokens (`INTEGRATION_ENCRYPTION_KEYS`); signed webhook (`X-Hub-Signature-256`) with verify handshake, routing by phone-number ID, `wamid` dedupe, delivery receipts; new numbers become enquiries; STOP/START consent; 24 h window and consent rules for text vs templates; template sync; shared inbox; development inbound simulator.
- New permissions `leads.read`, `leads.manage`, `leads.convert`, `whatsapp.send` (Manager, Front desk) and `whatsapp.manage` (Owner). New settings `WHATSAPP_PROVIDER`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_GRAPH_VERSION`, `INTEGRATION_ENCRYPTION_KEYS` (production refuses the fake provider and missing secrets). Blank secret settings now count as unset.
- `httpx` and `cryptography` are now direct dependencies.

**Frontend**
- Gym → Enquiries: pipeline board, searchable list, follow-ups (due now / next 7 days), enquiry page (details, consent, follow-ups, timeline, WhatsApp chat with text/template composer), conversion dialog (member + membership + payment + trainer), WhatsApp inbox, WhatsApp setup (connect number, webhook URL, template sync, simulator in development).
- Dashboard: Enquiries card (pipeline numbers and due follow-ups) replaces the "coming soon" item.

**Not done:** tests (by request, KI-7); live Meta validation and the limits in KI-29.

### Phase 13 — Community, events, competitions, Wall of Fame (2026-12-07)
**Backend**
- Migration `0013`: `member_privacy_settings`, `community_posts`, `post_reactions`, `post_comments`, `content_reports`, `notices`, `notice_reads`, `events`, `event_registrations`, `competitions`, `competition_participants`, `competition_score_entries`, `achievements` (all RLS) (ADR-037).
- Feed: staff announcements (pinning, branch targeting, comments on/off), trainer posts, automatic posts for published events/competitions and public achievements, reactions, comments, member reports, manager moderation (hide/restore, resolve reports), birthdays of opted-in members.
- Notices with categories, priority, branches, publish/expiry windows and read receipts.
- Events with capacity, waitlist and automatic promotion, registration deadline, front-desk registration, attendance marking, cancellation.
- Competitions scored from check-ins, completed workouts or audited staff entries; leaderboards exclude opted-out members and show first name + initial only.
- Achievements: staff-created (await member consent) or member-submitted (await approval); Wall of Fame; withdrawal at any time.
- Member privacy settings (birthday off by default, leaderboards on with opt-out). New permissions `community.read`, `community.post`, `community.manage`.

**Frontend**
- Gym → Community: feed with composer and birthdays, notices, events (registrations, waitlist), competitions (leaderboard, participants, score entry), Wall of Fame (approvals, add achievement), moderation queue.
- Trainer → Events: events, feed (trainer posts) and competitions.
- Member app: Community tab (feed with reactions/comments/reports, notices, events, challenges with leaderboards, Wall of Fame); unread notices on Home; Profile gets "My achievements" and Privacy.

**Not done:** tests (by request, KI-7); the limits in KI-28.

### Phase 12 — Peak-hour analytics (2026-12-07)
**Backend**
- Migration `0012`: `attendance_hourly_stats` and `attendance_daily_stats` (RLS), read models rebuilt from attendance records (ADR-036).
- Rollup engine: attendance writers mark changed days in Redis, `analytics.rollup` (every 2 min, `reports` queue) rebuilds them, `analytics.reconcile` (6-hourly) re-checks the last 3 days, `analytics.rebuild_gym` backfills after a visit-length or time-zone change; `python -m app.scripts.rebuild_attendance_stats` for backfills.
- `GET /gym/analytics/peak-hours` (heatmap, by hour, by weekday, daily series, today vs usual, busiest and quietest slots, estimate method and notes) and `GET /me/crowd-insights` (relative crowd levels for the member's branch; "Live" only with in/out devices). Both need the `biometric_attendance` feature.
- Gym setting `attendance_assumed_visit_minutes` (default 60). The dashboard no longer lists attendance and peak hours as upcoming.

**Frontend**
- Gym → Attendance → Peak hours: range, branch and measure filters; weekday × hour heatmap on a sequential lime ramp with a table view; today vs a usual day; by day of week; by hour; daily check-ins; plain-language notes on how numbers are estimated.
- Dashboard "Attendance today" card with usual busiest and quiet times.
- Member app home: crowd card ("Usually quiet at this time", hours today, quiet times later), with "Live" only where exits are recorded.
- Gym settings: repeat-punch window, typical visit length and raw-punch retention.

**Not done:** tests (by request, KI-7); the limits in KI-27.

### Phase 11 — Biometric attendance (2026-12-06)
**Backend**
- Migration `0011`: `integration_credentials` (global routing of agent tokens and ADMS serials, hashes only), `integration_agents`, `biometric_devices`, `biometric_enrollments` (with consent time), `raw_attendance_events` (append-only, partitioned by punch month, idempotent identity), `attendance_records`, `device_sync_logs`; RLS on all tenant tables (ADR-035).
- Ingestion: local-agent API (batch events, heartbeat with device config) and ZKTeco/eSSL ADMS push (`/iclock/cdata`, `/iclock/getrequest`, `/iclock/devicecmd`) with serial + IP allow-list, per-credential rate limits; Nginx routes `/iclock/` with its own limit.
- Processing worker (`attendance` queue + one-minute sweep): enrolment mapping, duplicate window, in/out pairing, unmapped queue, re-processing after linking; 6-hourly raw-event retention.
- Staff API: today's numbers, check-in list, front-desk check-in with membership warning, void; devices, agents (one-time tokens, rotation, disable), enrolments, sync logs; member `GET /me/attendance`.
- New permissions `attendance.read`, `attendance.record`, `devices.manage` (Manager; Front desk gets read/record).
- `agent/`: the FitnessOS local agent (SQLite offline buffer, idempotent batched uploads, heartbeat, `zk_tcp` and `csv_folder` sources), and an explicitly labelled ADMS simulator script.

**Frontend**
- Gym → Attendance: check-ins (today's stats, date/branch/source filters, front-desk check-in with member search, void), unknown device users (link with consent or ignore), devices and agents (add/edit, ADMS setup hint, one-time agent token, rotation, sync logs, enrolments).
- Member page attendance card (recent visits, check in, device user numbers); member app home shows visits this month and last visit.
- `docs/DEVICE_COMPATIBILITY.md`.

**Not done:** tests (by request, KI-7); hardware validation and the other limits in KI-26.

### Phase 10 — AI fitness & nutrition personalization (2026-12-06)
**Backend**
- `LLMProvider` interface with a Gemini adapter (`google-genai`, JSON-schema constrained output) and a deterministic fake provider for development; `AI_PROVIDER`, `GEMINI_API_KEY`, `AI_MODEL` settings (production refuses the fake and requires a key for Gemini).
- Migration `0010`: `ai_prompt_templates` (registered template versions with checksums) and `ai_generation_requests` (RLS; status, provider, model, template, tokens, latency, attempts, redacted payloads, created plan).
- `ai_plans` module: versioned prompt files, anonymised member context, grounded exercise and food catalogs, schema + domain validation with one repair attempt, draft creation (`origin = ai_assisted`) for workout and meal plans, meal-swap suggestions; Celery `ai.generate` task and a 15-minute `ai.maintenance` job (fails stuck requests, purges payloads after 90 days).
- API under `/gym/ai` (usage, workout drafts, nutrition drafts, meal alternatives, request status/list) gated by the `ai_plans` feature, the new `ai.generate` permission (Manager and Trainer templates) and the `ai_generations.monthly` allowance.
- Publishing an AI-assisted plan requires `ai_reviewed: true` and is audited (`ai_plan.approved`); member plan responses include `plan_origin`. ADR-034.
- Demo seed: the Growth demo plan includes AI drafts (30/month).

**Frontend**
- AI drafts card on staff and trainer member pages: allowance, request workout or meal plan drafts (goal, level, days, session length, equipment, cuisine, notes), live status, link to review the draft, rejection reasons.
- Nutrition plan editor: "Suggest swaps" per meal adds AI-suggested alternatives to the draft.
- Plan builders show an AI-assisted notice and require a review confirmation to publish; the member app shows a neutral disclosure on AI-assisted plans.

**Not done:** tests and the live Gemini smoke test (KI-7); prompt tuning and other limits (KI-25).

### Phase 9 — Nutrition, BMI & body metrics (2026-12-05)
**Backend**
- Migration `0009`: `member_fitness_profiles` (height, activity, goal, diet, allergies, medical flags with consent), `body_metrics`, `foods` (59-food global library seeded with stable ids; custom foods per gym; RLS read global + own, write own), `nutrition_targets` (calculated with snapshot, or manual), `nutrition_plans` / `nutrition_plan_versions` / `nutrition_meals` / `nutrition_meal_options` / `nutrition_option_items` (immutable once published, ADR-033), `nutrition_assignments` (one active per member), `nutrition_logs` / `nutrition_log_meals` / `nutrition_log_items`.
- Calculations: BMI (WHO + optional Asian cut-offs), Mifflin-St Jeor / Katch-McArdle BMR, TDEE, goal-based calories with safety floors, macros and fiber; refuses to calculate for minors, over-65s and members with medical flags.
- Progress API (every plan): fitness profile, body measurements, BMI and targets for staff (`progress.read|record`) and for members themselves. Nutrition API (`nutrition` feature): foods, plans (draft/publish/duplicate/archive/versions), assignments, target calculation and saving, member day view and per-meal logging (planned, alternative, custom foods, skipped; portion multiplier).
- New permissions `nutrition.read|manage|publish|assign`, `progress.read|record` (Manager and Trainer templates; Front desk gets progress).

**Frontend**
- Gym and trainer: Nutrition plans list, plan builder (meals, planned option + approved alternatives, food items with grams, live macro totals, publish, duplicate, archive, assign), food library with custom foods; member pages get a Nutrition card (assign, switch, personalise, logging adherence) and a Progress section (profile, BMI, targets calculator, measurements, weight chart).
- Member app: Train → Meals tab to log each meal against the plan with totals vs targets; Progress page with profile, measurements, weight trend and a targets estimate.

**Not done:** tests (by request, KI-7); food data verification, recipes, weekly plans and demo data (KI-24).

### Phase 8 — Workout management (2026-12-05)
**Backend**
- Migration `0008`: `exercises` (64-exercise global library seeded with stable ids; custom per gym; RLS read global + own, write own), `workout_plans`, `workout_plan_versions`, `workout_days`, `workout_day_exercises`, `workout_assignments` (one active per member), `workout_logs`, `workout_set_logs`; triggers making published versions immutable (ADR-032).
- Plans API: templates and personal plans, draft editing, publish (optionally moving members to the new version), discard draft, duplicate, archive; version history.
- Assignments: single or bulk (`workouts.assign_bulk`), trainers limited to their clients; completion stats per assignment.
- Member logging: plan with suggested next day and last performance per exercise, start / log sets / undo set / finish with effort / abandon, history.
- New permissions `workouts.read|manage|publish|assign|assign_bulk` (Trainer and Manager templates updated); everything gated by the `workouts` plan feature. Demo seed: a published 3-day template assigned to the demo member.

**Frontend**
- Gym and trainer: Workout plans list, plan builder (days, exercises, sets/reps/load/rest/tempo/superset, approved alternatives, reorder, save draft, publish, duplicate, archive, version history, assign), exercise library with custom exercises; workouts card on member pages (assign, switch, personalise a copy, completion, history).
- Member app: Train screen with day picker, set-by-set logging, last-time hints, alternative swaps, rest timer with vibration, effort rating and finish.

**Not done:** tests (by request, KI-7); media, progression and offline logging (KI-23).

### Phase 7 — Trainer management (2026-11-30)
**Backend**
- Migration `0007` (RLS): `trainer_profiles`, `trainer_assignments` (one active primary per member, history kept), `trainer_sessions`; `member_notes.visibility`.
- Trainers API: list with client counts and upcoming sessions, profile (bio, specialisations, certifications, branches, accepting clients) editable by managers or the trainer, assign/reassign/unassign members.
- PT sessions: book (trainers for their own assigned members; managers for anyone), overlap check, complete / no-show / cancel.
- Trainer workspace (ADR-031): dashboard (clients, today's sessions, memberships ending soon), my members, member view without money data, coaching notes shared with staff.
- New permissions `trainers.read`, `trainers.manage`, `trainers.workspace`, `members.read_assigned`; Trainer, Manager and Front desk templates updated. New `require_any_permission` guard.
- Demo seed: the demo coach gets a profile, four clients and two PT sessions.

**Frontend**
- Gym: Trainers list and trainer page (profile, clients, assign members, 2-week PT schedule, book sessions); member page shows and edits trainers; staff notes can be shared with trainers.
- Trainer app: Today (sessions, clients ending soon), My members, member view with coaching notes and sessions, Schedule, Profile.

**Not done:** tests (by request, KI-7); PT session counting against plans and member-side booking (KI-22).

### Phase 6 — Members, memberships & payments (2026-11-30)
**Backend**
- Migration `0006` (all tenant tables, RLS): `members` (codes, home branch, emergency contact, soft delete, link to app account), `member_notes`, `membership_plans`, `member_subscriptions` (plan-term snapshot), `membership_freezes`, `membership_status_history`, `reminder_rules`, `payments`, `payment_allocations`, `gym_sequences`, `notifications`; `invitations.member_id`. Payment rows can't be deleted by runtime roles.
- Members API: search/filter (status, branch, ending within N days, with balance), create (member limit, auto member code, duplicate-phone check), edit, archive, notes, app invitation linked to the member record (accepting any member invitation now creates or links a member record).
- Memberships (ADR-028): plans CRUD (edits affect future sales only), sell with discount and first-time registration fee, renew (Idempotency-Key), freeze / end freeze within plan limits, cancel with optional write-off; derived states scheduled → active → frozen → grace → expired.
- Payments (ADR-029): record with automatic or explicit allocation, gap-free receipt numbers, void, PDF receipts (ReportLab), idempotency.
- Reports: payments (collected, voided, by method, by day) and memberships (sold, renewals, booked, discounts, cancelled, ended, active, ending in 7/30 days, outstanding, sales by plan), always for a gym-local date range.
- Hourly `memberships.daily` job: state refresh and renewal reminders as in-app notifications (ADR-030), configurable reminder days.
- Member self-service: `/me/membership`, `/me/payments`, receipts, notifications.
- Branch scope enforced for members and payments. Member limit now counts member records. Dashboard gains members and revenue widgets.
- Demo seed: three membership plans, eight members with terms and payments (one linked to the demo member login).

**Frontend**
- Members list with search and filters; add-member flow (details → membership → payment); member page (memberships with freeze / end freeze / cancel, payments with receipts and void, take payment, renew or sell, edit, invite to app, delete, staff notes).
- Membership plans page with reminder-day settings; Payments page with date range, method filter, receipts and summary reports.
- Member app: home with membership card (days left, status, dues) and updates; profile with membership history, payments and receipt downloads.
- Dashboard: active members, ending in 7 days, collected this month/today, outstanding dues.

**Not done:** tests (by request, KI-7); refunds, credits and online payments (KI-19); emailed/GST receipts (KI-20).

### Phase 5 — Gym owner dashboard & gym management (2026-11-30)
**Backend**
- Migration `0005`: gym `about`, `website`, `brand_color`.
- `PATCH /gym/profile` (name, legal name, contacts, time zone, about, website, brand colour).
- Staff management: change roles and branch access, disable/enable (ADR-027: no managing people with more access than you, last owner protected, no self-disable; changes apply on the next request).
- Custom roles: create/edit (needs `custom_roles` feature), delete when unused; permissions limited to the editor's own.
- `GET /gym/dashboard`: real counts (members with app access, owners, staff, trainers, branches, pending invitations, joins in 30 days), plan status and limits, setup checklist, recent activity (when the plan has the activity log), and explicit "available in Phase N" markers for revenue, renewals, attendance, peak hours, community and leads.
- `GET /gym/support-sessions`: owners see every platform support access with its reason.
- New permissions `staff.manage`, `roles.manage`, `dashboard.read` (Manager and Front desk templates updated).
- OpenAPI schema names de-duplicated (dashboard/activity/support schemas).

**Frontend**
- Gym dashboard with greeting in the gym's time zone, KPIs, setup checklist, plan limits, recent activity and "coming soon" widgets labelled by phase (no placeholder numbers).
- Staff & roles page: team list with search, edit roles and branch access, disable/enable; invitations list with revoke; invite dialog (staff with role, trainer, member, co-owner for owners); roles with copy-to-custom and a permission editor.
- Settings: profile editing dialog (incl. brand colour), weekly opening hours per branch, FitnessOS support access history.
- Gym routes restructured so built sections have real pages; remaining sections keep their phase placeholders.

**Not done:** tests (by request, KI-7); branch-scope enforcement (KI-17).

### Phase 4 — SaaS subscriptions & entitlements (2026-11-30)
**Backend**
- Migration `0004`: `features`, `saas_plans`, `saas_plan_prices` (one active price per interval/currency), `saas_plan_features`, `gym_subscriptions` (one open per gym), `gym_subscription_events`, `gym_entitlement_overrides`, `platform_invoices` (+ number sequence), `platform_payments` (idempotency key); money rows can't be deleted by runtime roles.
- Feature catalog in code (13 features: 4 limits, 9 on/off), synced by `sync_catalog`.
- Plans API: create/edit/activate/retire, full feature & limit grid, prices (new price replaces the active one for new subscribers).
- Subscriptions: assign plan (trial or bill now), change plan, cancel now or at period end, resume; history events; per-gym overrides with reason and expiry.
- Manual billing (ADR-025): invoices with GST, payments with Idempotency-Key, void; hourly lifecycle job (`subscriptions.run_lifecycle` on Celery beat, plus `POST /platform/billing/run-lifecycle`). Gym status follows the subscription; reactivation re-derives it.
- Entitlements (ADR-026): `require_feature` guard, `enforce_limit` with advisory locks; limits on branches, staff and member invitations; audit log gated by the `audit_log` feature.
- Gym onboarding can pick a plan, price and trial. Self-serve `POST /auth/register-gym` with a trial (off by default) and `GET /auth/signup-config`.
- Platform gym list/detail show plan and subscription status. Demo seed creates Starter / Growth / Pro plans and subscribes both demo gyms.

**Frontend**
- Platform: SaaS plans list + create, plan editor (details, prices, feature/limit grid), Billing page (invoice filters, record payment with idempotency key, void, run lifecycle), subscription panel on the gym page (plan change, cancel/resume, entitlements with usage meters, overrides, history, invoices), plan selection when registering a gym.
- Gym: "Plan & usage" page (plan, limits with usage, invoices, overdue warning).
- Public `/register` trial signup (shown only when enabled), "Start a free trial" link on sign-in; plan-locked errors explain that an upgrade is needed.

**Not done:** tests (by request, KI-7); invoice PDFs/emails, GSTIN, proration, refunds (KI-14); payment provider adapter (Q3).

### Phase 3 — Platform admin & tenant management (2026-11-29)
**Backend**
- Migration `0003`: gym profile columns (legal name, country, currency, contacts, logo, validated `settings` jsonb, status reason/time, created_by); `branches` (RLS, existing gyms backfilled with a Main branch); `files` (RLS); `support_sessions`; support links on `auth_sessions` and `audit_logs`.
- Platform API (platform-scope tokens only): dashboard with live cross-gym counts, gym list (search, status filter, owner, member/staff/branch counts), gym detail, onboarding (gym + system roles + Main branch + owner invitation in one transaction), edit, suspend/reactivate with reason (cache bump makes enforcement immediate), owner invitations, platform activity log.
- Support sessions (ADR-022): reason-required, read or write, max 60 minutes; owner-level visibility; writes refused in read mode (`SUPPORT_READ_ONLY`); automatic fallback to the platform console on expiry; every audit row tagged with the support session.
- Gym API: profile (any gym user), logo, settings (`gym.manage`), branches (`branches.read` / `branches.manage`, opening hours validation, last active branch can't be deactivated).
- Files module (ADR-023): upload intents with signed size and type, verification on complete (HEAD + magic bytes), presigned downloads after permission checks. Storage client signs browser URLs against `S3_PUBLIC_ENDPOINT_URL`; dev bucket CORS. Fixed a runtime import of the dev-only `mypy_boto3_s3` stubs.
- `PlatformDatabase` (BYPASSRLS role, ADR-024); new permission keys `gym.manage`, `branches.read`, `branches.manage` added to the role templates.

**Frontend**
- Platform console: overview (KPIs, gyms by status, monthly registrations, recent gyms), gyms table with search/filter/pagination, gym registration form, gym detail (profile, owners and pending invitations, branches, support history, activity, plus edit / suspend / reactivate / invite owner / start support dialogs), platform activity page.
- Gym settings page: logo upload (direct to storage), branches list with add/edit, preferences.
- Support banner with "End support session"; the gym surface accepts support sessions.
- Shared UI: dialog (native `<dialog>`), select/textarea/field, table, pagination, stat card, page header, formatting helpers.

**Not done:** automated tests (by request, KI-7); `POST /auth/register-gym` moved to Phase 4; image re-encoding (KI-10).

### Phase 2 — Authentication & authorization (2026-11-29)
**Backend**
- Migration `0002`: `users`, `gyms` (minimal), `gym_users`, `roles`, `role_permissions`, `gym_user_roles`, `permission_catalog`, `auth_sessions`, `refresh_tokens`, `password_reset_tokens`, `invitations`, `audit_logs`. Composite `(gym_id, id)` FKs; RLS (FORCE) on every tenant table; self-membership read policy on `gym_users` (ADR-021); audit log append-only (UPDATE/DELETE revoked).
- Auth API: login (email or phone, optional gym), refresh with rotation and reuse detection (reuse revokes the whole session), logout, logout-all, switch-tenant, me, sessions list/revoke, forgot/reset/change password. Refresh token only in `__Host-fos_rt` (httpOnly, Secure, SameSite=Strict); cookie endpoints require `X-FOS-CSRF: 1`.
- argon2id hashing with transparent rehash, password policy (length, common list, no own identifiers), timing-equalised unknown-user path. HS256 JWT with `kid` keyring (ADR-018).
- Request context: token-derived tenant, Redis-cached context with gym/user version invalidation and session-revocation markers, DB fallback. Guards `public`, `authenticated`, `platform_admin`, `require_permission(key)`; gym status enforcement (suspended/expired → read-only; suspended blocks member/trainer sign-in; closed blocks all).
- Permission catalog in code (`staff.read`, `staff.invite`, `roles.read`, `audit.read`) synced to the DB; system role templates resolved from code (ADR-019). Invitations with anti-escalation (only owners invite owners; granted role ⊆ inviter's permissions).
- Gym endpoints: staff list/detail, roles, permission catalog, invitations (create/list/revoke), audit log.
- Rate limits: login (per IP, per IP+identifier, per identifier), password forgot/reset, invitation accept, refresh, 300/min per user.
- Email interface (SMTP / memory / console; fakes refused in production). Scripts: `sync_catalog`, `create_platform_admin`, `seed_demo` (dev only).

**Frontend**
- Sign in, forgot password, reset password, invitation accept and gym picker screens (React Hook Form + Zod, field-level server errors).
- In-memory access token, single-flight cross-tab refresh (Web Locks), automatic refresh and replay on `TOKEN_EXPIRED`.
- Route guarding: Next 16 `proxy.ts` redirects to sign-in without a session cookie; `AuthGate` sends each role to its own surface. Account menu (switch gym, sign out, sign out everywhere). Home page now routes signed-in users.

**Infrastructure**
- Mailpit service for development email; `JWT_KEYS`, email and `PUBLIC_APP_URL` settings; `migrate` also syncs the permission catalog; dev scripts `seed-demo` and `create-admin`; CI env updated.

**Not done:** automated tests for this phase (by request, KNOWN_ISSUES KI-7); `POST /auth/register-gym` (Phase 3); sessions management UI.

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
