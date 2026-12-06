# FitnessOS — Development Roadmap

Status: **Phase 17 implemented (2026-12-11; automated tests and device checks deferred by request, see KNOWN_ISSUES KI-7; limits in KI-32). Next: Phase 18, Testing & hardening.**

## 1. Phase checklist

| Phase | Title | Status |
|---|---|---|
| 0 | Planning & architecture | ✅ Approved 2026-11-29 (open questions Q1–Q9 on defaults) |
| 1 | Project initialization | ✅ Complete 2026-11-29 |
| 2 | Authentication & authorization | 🟡 Implemented 2026-11-29, tests deferred (KI-7) |
| 3 | Platform admin & tenant management | 🟡 Implemented 2026-11-29, tests deferred (KI-7) |
| 4 | SaaS subscriptions & entitlements | 🟡 Implemented 2026-11-30, tests deferred (KI-7) |
| 5 | Gym owner dashboard & gym management | 🟡 Implemented 2026-11-30, tests deferred (KI-7) |
| 6 | Members, memberships & payments | 🟡 Implemented 2026-11-30, tests deferred (KI-7) |
| 7 | Trainer management | 🟡 Implemented 2026-11-30, tests deferred (KI-7) |
| 8 | Workout management | 🟡 Implemented 2026-12-05, tests deferred (KI-7) |
| 9 | Nutrition, BMI & body metrics | 🟡 Implemented 2026-12-05, tests deferred (KI-7) |
| 10 | AI fitness & nutrition personalization | 🟡 Implemented 2026-12-06, tests and live Gemini smoke test deferred (KI-7, KI-25) |
| 11 | Biometric attendance | 🟡 Implemented 2026-12-06; tests deferred (KI-7); hardware validation pending (KI-26) |
| 12 | Peak-hour analytics | 🟡 Implemented 2026-12-07, tests deferred (KI-7) |
| 13 | Community, events, competitions, Wall of Fame | 🟡 Implemented 2026-12-07, tests deferred (KI-7) |
| 14 | WhatsApp leads & CRM | 🟡 Implemented 2026-12-08; tests deferred (KI-7); live WhatsApp validation pending (KI-29) |
| 15 | Notifications | 🟡 Implemented 2026-12-09; tests deferred (KI-7); limits in KI-30 |
| 16 | Reporting & analytics | 🟡 Implemented 2026-12-10; tests deferred (KI-7, incl. the totals cross-check); limits in KI-31 |
| 17 | Member PWA | 🟡 Implemented 2026-12-11; Lighthouse and device install checks deferred (KI-7); limits in KI-32 |
| 18 | Testing & security hardening | ⬜ |
| 19 | Production deployment | ⬜ |
| 20 | Final documentation & handover | ⬜ |

**Definition of done for every phase:** code implemented (no pseudocode), migrations applied cleanly up *and* down, unit + API tests passing, tenant-isolation and permission tests for every new endpoint, frontend screens wired to real APIs with loading/empty/error states, lint + typecheck clean, docs + CHANGELOG + KNOWN_ISSUES updated, and a phase report (done / not done / known issues / next).

## 2. Roadmap adjustments to the master prompt order

The master prompt's order is kept. A few cross-phase dependencies are handled explicitly so nothing gets faked:

| Issue | Resolution |
|---|---|
| Phase 2 (tenant-aware auth) needs gyms before Phase 3 builds gym management | Phase 2 creates a minimal `gyms` table (id, name, slug, status, timezone) and `gym_users`. Phase 3 extends it |
| Phase 5 dashboard asks for attendance, community and event stats that are built in Phases 11–13 | Phase 5 builds dashboard widgets with real data for what exists (members, revenue once P6 lands) and shows explicit "Available after setup of X" empty states for the rest. No fake numbers. Widgets are wired up in their own phases |
| Phase 6 renewal reminders need notifications (Phase 15) | Phase 6 adds the minimal `notifications` table + in-app channel + outbox. Phase 15 adds email/WhatsApp/push, preferences, delivery tracking |
| Member portal pages are needed from Phase 6 onward, but PWA is Phase 17 | Each phase ships its member screens in `/m` (mobile-first). Phase 17 adds manifest, service worker, offline cache, push, install flows and polish |
| Testing is Phase 18 | Tests are written in **every** phase (DoD). Phase 18 adds the full Playwright scenario suite, security scans, load sanity checks and fixes |
| Phase 4 billing needs a payment provider decision | Phase 4 implements billing records + manual/offline invoicing + the `PaymentProvider` interface. A provider adapter is added once you pick one (open question Q3) |

## 3. Phase scope summary

| Phase | Key deliverables | Exit criteria (abridged) |
|---|---|---|
| **1** | Monorepo; FastAPI app factory, settings, structlog, error envelope, health endpoints; async SQLAlchemy + Alembic baseline (DB roles, RLS helper); Redis client; Celery app + test task; Next.js shell with tokens, fonts, 4 layouts (empty states), API client + OpenAPI typegen; Docker Compose (postgres, redis, storage (RustFS), api, worker, beat, web, nginx); `.env.example`; dev scripts (PowerShell + Bash); CI skeleton | `docker compose up` brings all services to healthy; `/health/ready` checks DB+Redis+storage; frontend renders layouts; pytest + vitest + one Playwright smoke test pass |
| **2** | users, gyms (minimal), gym_users, roles, permissions, refresh tokens, invitations, password reset, audit log; login/refresh/logout/switch-tenant; permission engine; request context; RLS session hook; login UI + route guarding | Auth flows tested; refresh reuse revokes family; cross-tenant attempts return 404 at both app and RLS level; permission matrix test green |
| **3** | Platform dashboard (real counts), gym CRUD + onboarding (create owner + invite), branches, tenant settings, suspension/reactivation enforcement, support sessions, files module (logo upload) | Suspended gym blocks member/trainer login & writes; isolation tests for branches/files |
| **4** | Features catalog, SaaS plans + prices + features editor, gym subscriptions, trials, lifecycle job, overrides, platform invoices/payments (manual), entitlement + limit guards, owner "My plan & usage" page | Disabling a feature in a plan blocks its API with `FEATURE_NOT_IN_PLAN`; member limit blocks create at the limit; trial expiry transitions verified by time-travel tests |
| **5** | Gym profile, timings, branding, settings, staff + custom roles UI, gym dashboard (members/revenue/trainers once data exists) | Owner manages settings; dashboard queries tenant-scoped and tested |
| **6** | Members + profiles + onboarding, membership plans, subscriptions with freeze/unfreeze/renew/expire/grace/cancel state machine, payments + allocations + receipts (PDF), outstanding balances, reminder rules + scheduled in-app reminders, member list search/filter, member `/m` membership & payments screens, membership/payments reports | Full lifecycle tests incl. timezone edges; partial payments reconcile; reports match ledger |
| **7** | Trainer profiles, assignments, trainer dashboard, member workspace, notes, (optional) PT session schedule | Trainer sees only assigned members (tested) |
| **8** | Exercise library (global seed + custom), plan builder (versions, days, exercises, alternatives), duplicate/archive/publish, single + bulk assignment, member Train screen with rest timer + set logging | Published versions immutable; history retained; completion tracked |
| **9** | Calculation service (BMI, BMR Mifflin-St Jeor/Katch-McArdle, TDEE, targets, safety rules) with exhaustive unit tests; foods DB; nutrition plan builder with alternatives; member daily nutrition with swaps, portion changes and recalculated totals; body metrics + progress charts | Swap preserves plan and recalculates; calculations tested against reference values |
| **10** | `LLMProvider` + Gemini adapter, prompt templates, context builder, async generation, validation & repair, drafts → review → approve → publish, logging, entitlement limits | Failure modes (timeout, invalid JSON, unknown exercise IDs) handled; fake provider tests; one live Gemini smoke test when a key is supplied |
| **11** | Device registry, credentials, adapter interface, **one validated adapter** for the device family you actually have, raw event ingestion, processing worker (map/dedupe), unmapped queue, sync logs, monitoring, local agent if the device needs LAN pull, compatibility doc | End-to-end with real hardware (or vendor-documented simulator, explicitly labelled) |
| **12** | Hourly/daily aggregates, peak-hour heatmaps, busy days/quiet hours, member crowd insights with honest labelling | Numbers reproducible from attendance records |
| **13** | Feed, notices (+reads), events (+registration/capacity), competitions (+leaderboards from configured metrics), achievements with consent + approval, Wall of Fame, birthdays with privacy, reactions/comments, moderation | Privacy defaults tested; leaderboards exclude opted-out members |
| **14** | Leads CRM + pipeline, follow-ups, conversion workflow → member + subscription + payment + trainer, WhatsApp Cloud API adapter (webhook verify, inbound, templates, 24 h window, opt-in) | Conversion transactional; webhook signature tests; live validation needs a WABA test number |
| **15** | Email/WhatsApp/push channels, preferences, delivery tracking, retries, template management | Preferences respected; failure paths logged + retried |
| **16** | Report catalog (gym + platform), filters, CSV export, PDF export where appropriate | Report totals cross-checked against source tables in tests |
| **17** | Manifest, service worker (Serwist), install prompts, offline cache for today's plan, push permission UX, update flow, mobile polish | Lighthouse PWA checks; install tested on Android Chrome + iOS Safari |
| **18** | Playwright scenario suite (18 scenarios from master prompt), security tests, ZAP baseline, 2FA for owners/admins, DSR export/delete, dependency audits | All green; findings fixed or logged |
| **19** | Prod compose, Nginx + certbot, VPS hardening, backups + restore drill, monitoring, CI/CD deploy, migration procedure | Live on HTTPS with documented runbooks |
| **20** | Final docs & handover set | Docs reviewed end-to-end |

## 4. Dependency map

```mermaid
flowchart TD
  P1[1 Init] --> P2[2 Auth/RBAC]
  P2 --> P3[3 Platform & tenants]
  P3 --> P4[4 Subscriptions & entitlements]
  P4 --> P5[5 Gym mgmt & dashboard]
  P5 --> P6[6 Members/memberships/payments]
  P6 --> P7[7 Trainers]
  P7 --> P8[8 Workouts]
  P8 --> P9[9 Nutrition & metrics]
  P9 --> P10[10 AI personalization]
  P8 --> P10
  P6 --> P11[11 Biometric attendance]
  P11 --> P12[12 Peak hours]
  P6 --> P13[13 Community/events/competitions]
  P11 -.attendance metric.-> P13
  P8 -.workout metric.-> P13
  P6 --> P14[14 Leads & WhatsApp]
  P6 --> P15[15 Notifications]
  P14 --> P15
  P12 --> P16[16 Reports]
  P13 --> P16
  P14 --> P16
  P15 --> P17[17 PWA]
  P16 --> P18[18 Testing & hardening]
  P17 --> P18
  P18 --> P19[19 Deployment]
  P19 --> P20[20 Handover]
```
After Phase 6, phases 11 (hardware-dependent) and 14 (Meta-account-dependent) could run earlier if their external prerequisites are ready sooner. That would be a re-ordering, done only with your approval.

## 5. Risk analysis

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Biometric devices at target gyms use undocumented/closed protocols | High | High | Device survey before Phase 11 (Q1); support one family properly; local agent; vendor API path; document limits; never fake data |
| Cross-tenant leak via a missed filter | Medium | Critical | Three-layer isolation incl. RLS `FORCE`; mandatory isolation tests; route audit |
| Scope size: 20 phases of a large product | High | High | Strict phase gates; MVP cut-line proposal below; avoid gold-plating |
| WhatsApp Business onboarding (Meta verification, template approval, per-conversation pricing) | Medium | Medium | Start Meta Business verification early; CRM works without WhatsApp; templates managed in-app |
| AI output quality/safety (unsafe calorie targets, unknown exercises) | Medium | High | Grounded IDs, schema validation, calculation-service bounds, mandatory trainer approval |
| Nutrition/health liability | Medium | High | "Estimated" labelling, conservative safety rules, no targets for minors/pregnancy flags, disclaimers, legal review |
| Single-VPS failure / data loss | Medium | High | Off-site encrypted backups, restore drills, documented rebuild; split DB later |
| DPDP compliance obligations | Medium | High | Data minimisation, consent records, DSR workflows, legal review pre-launch |
| Payment provider choice delays Phase 4 | Low | Medium | Manual billing records first, provider adapter later |
| iOS PWA push/installation limitations | Medium | Low | Document; in-app notifications as baseline; push optional |
| Food database licensing | Medium | Medium | Verify licence of any dataset (IFCT, USDA FDC public domain) before seeding |
| Toolchain drift (Next.js/Tailwind major versions) | Medium | Low | Pin exact versions in Phase 1, Renovate/Dependabot later |

**Proposed MVP cut-line** (to sell to the first gyms sooner, if you want it): Phases 1–9 + 11 + 15 (in-app/email) + minimal 16 + 19. AI, community, WhatsApp and the full PWA follow. This is only a suggestion; the default plan is still all phases in order.

## 6. Development environment setup plan

Detected on this machine (2026-11-29): Docker 29.8 ✅, Node 24.16 ✅ (npm 8.9 is old, so pnpm via Corepack is planned), Python 3.13 / 3.14 ✅, Git 2.36 ✅, Redis 5 (native) — not used, Compose runs Redis 7. `psql` not installed (not required; use `docker compose exec postgres psql`).

Phase 1 will provide:
1. `docker compose up -d` → postgres 17, redis 8, RustFS, migrate (one-shot), api, worker, beat, web, nginx at `http://localhost:8080`. Hot reload runs on the host (`dev api` / `dev web`) against `dev infra`.
2. Backend local option: `uv sync` → `uv run uvicorn app.main:app --reload` against Compose DB/Redis.
3. Frontend local option: `corepack enable && pnpm install && pnpm dev`.
4. `make` (or `scripts/*.ps1` + `scripts/*.sh` for Windows/Unix): `up`, `down`, `migrate`, `revision`, `test`, `lint`, `typegen`, `seed-demo`, `e2e`.
5. Pre-commit hooks (ruff, eslint, gitleaks): deferred, CI runs the same checks.
6. CI (GitHub Actions): backend lint/type/test with Postgres+Redis services, frontend lint/type/test/build, Playwright smoke.

## 7. Open questions for approval

| # | Question | Default if you don't specify |
|---|---|---|
| Q1 | Which biometric devices (brand/model/firmware) do your pilot gyms use? | Design for ZKTeco/eSSL ADMS push + local agent; validate in Phase 11 |
| Q2 | Launch market, currency, tax: India / INR / GST invoices? | India, INR, GST fields on invoices, `Asia/Kolkata` default timezone |
| Q3 | SaaS billing provider (Razorpay, Stripe, Cashfree, manual only)? | Manual billing records + provider interface; Razorpay adapter when confirmed |
| Q4 | Staff roles beyond Owner/Trainer (Manager, Front Desk)? | Yes: templates for Manager + Front Desk, custom roles behind an entitlement |
| Q5 | Gym owner self-signup with trial, or platform-admin-created gyms only? | Both, self-signup toggle in platform settings (off by default) |
| Q6 | Production object storage (self-hosted on VPS vs Cloudflare R2 / Backblaze B2)? | R2 or B2 (off-box durability); RustFS in dev (ADR-015) |
| Q7 | Domain(s)? Single app domain vs per-gym subdomains? | Single domain (`app.<domain>`); per-gym subdomain/branding later |
| Q8 | Accept the stack additions: TanStack Query, Serwist, structlog, uv, pnpm, Vitest? | Yes (see DECISIONS.md) |
| Q9 | GitHub repository for CI/CD? | Local git only until you provide a remote |
