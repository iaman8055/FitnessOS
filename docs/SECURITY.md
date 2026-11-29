# FitnessOS — Security Architecture

Status: **Phase 0 draft — awaiting approval.**

## 1. Threat model (top risks, in priority order)

| # | Threat | Primary controls |
|---|---|---|
| T1 | Cross-tenant data access (gym A reads gym B) | Token-derived tenant, tenant repositories, composite FKs, PostgreSQL RLS, 404-not-403, automated isolation test suite |
| T2 | Privilege escalation inside a gym (member → staff, trainer → unassigned members) | Server-side permission engine, resource policies, permission-matrix tests |
| T3 | Account takeover | argon2id, rate limiting + lockout, refresh rotation with reuse detection, session revocation, optional 2FA for owners/admins (later phase) |
| T4 | Exposure of sensitive personal data (body metrics, photos, health notes, phone numbers, birthdays) | Data minimisation, privacy settings, consent gates, field-level encryption for medical notes, PII-redacted logs |
| T5 | Forged device or webhook traffic (fake attendance, fake WhatsApp messages, fake payment success) | Per-device credentials, signature verification, replay windows, payment state confirmed server-to-server |
| T6 | Secret leakage (API keys, device credentials, WhatsApp tokens) | Env-only secrets, encrypted-at-rest integration credentials, no secrets in frontend bundle, `.env` gitignored, secret scanning in CI |
| T7 | Injection & XSS | ORM parameterisation, Pydantic validation, React escaping, no `dangerouslySetInnerHTML` for user content (sanitised Markdown only), CSP |
| T8 | Abuse / DoS of public endpoints | Nginx + app rate limits, payload size caps, async ingestion |

## 2. Authentication

- **Passwords:** argon2id (`argon2-cffi`, OWASP-recommended parameters), min length 10, checked against a common-password list, no composition rules. Plain passwords are never logged.
- **Access token:** JWT, **15 min**, signed (EdDSA or HS256 with a ≥256-bit secret; RS/EdDSA preferred so keys can rotate with `kid`). Claims: `sub` (user id), `scope` (`platform`|`tenant`), `gid` (gym id when tenant), `gu` (gym_user id), `sid` (session/family id), `iat`, `exp`, `iss`, `aud`, `jti`. Permissions are **not** embedded. They're loaded from cache per request so revocation takes effect immediately.
- **Refresh token:** opaque 256-bit random, stored **hashed** in `refresh_tokens`, **30 days** sliding (members) / **7 days** (staff/admins), sent only as `__Host-fos_rt` cookie: `HttpOnly; Secure; SameSite=Strict; Path=/`.
- **Rotation + reuse detection:** every refresh issues a new token and revokes the old one. Presenting an already-rotated token revokes the **whole family** (likely theft) and logs a security event.
- **Logout** revokes the family. **Logout-all** revokes every family for the user. Password change/reset revokes all sessions.
- **Password reset:** single-use token (hashed in DB), 30-min expiry, the same response whether or not the account exists, rate limited.
- **Invitations:** members/staff are invited by the gym; the invite token is single-use and expires in 7 days.
- **Tenant switching:** `POST /auth/switch-tenant {gym_id}` is checked against active `gym_users` rows and issues a new pair. The old access token expires naturally.
- **Platform admin support access:** explicit, time-boxed (≤60 min), reason required, banner shown, audited, read-only unless write mode is granted.
- **2FA (TOTP)** for platform admins and gym owners: planned for Phase 18 hardening (documented as a known gap until then).

## 3. Authorization

1. **RBAC with DB-configurable roles.** Permission keys (`members.read`, `members.read_all`, `members.update`, `payments.record`, `payments.void`, `workouts.publish`, `community.moderate`, `devices.manage`, …) are declared in code per module. Gyms map them to roles (system templates: Owner, Manager, Front Desk, Trainer, Member; custom roles allowed by entitlement).
2. **Resource policies** in services: trainer ↔ active assignment, member ↔ self, branch scope ↔ record's branch.
3. **Entitlements:** `require_feature("nutrition")` and `enforce_limit("members.max")` as dependencies/service guards. The frontend only *reflects* `GET /auth/me` entitlements for UX.
4. **Default deny:** a route without an explicit permission dependency fails a startup check (route-audit test).
5. **Permission-matrix tests:** a parametrised test hits every endpoint as every role (plus "other gym" users) and compares against an expected matrix file.

## 4. Tenant isolation (see ARCHITECTURE §4)

Token-derived context → tenant repository filters → composite FKs → RLS (`FORCE`, fail-closed) → 404 for foreign IDs. Background tasks, WebSockets, files and webhooks each resolve tenant server-side. **Mandatory isolation tests** for every new module: create the same resources in gym A and gym B, then try read/update/delete/list/reference across the boundary with valid gym-A credentials, including IDs smuggled in bodies and query params.

## 5. Web security

- **Single origin** (Nginx serves web + API on the same host), so CORS is closed by default. Allowed origins are listed explicitly by env for dev only.
- **CSRF:** API calls use Bearer tokens (not ambient cookies), so they aren't CSRF-able. The one cookie-authenticated endpoint (`/auth/refresh`, `/auth/logout`) requires `SameSite=Strict` **and** a custom header (`X-FOS-CSRF: 1`), which a cross-site form can't send without a CORS preflight.
- **Headers (Nginx + middleware):** `Strict-Transport-Security` (1 y, includeSubDomains), `Content-Security-Policy` (nonce-based scripts, `frame-ancestors 'none'`, `connect-src 'self'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (camera/mic off except where needed), `Cross-Origin-Opener-Policy: same-origin`.
- **XSS:** React escaping. Community posts are plain text + a restricted Markdown subset rendered by a sanitiser. Uploaded SVGs are not served inline.
- **Input validation:** Pydantic models with strict types, length limits, E.164 phones, enum checks. Request body limit (1 MB default; uploads go direct to S3 via presigned URL with size/type constraints).
- **SQL injection:** SQLAlchemy parameterised queries only. Raw SQL is limited to migrations and reviewed analytics queries using bound parameters.

## 6. Files

- Private bucket. Object key `gyms/{gym_id}/{module}/{uuid}`, so no user-controlled path segments.
- Upload: server issues a presigned PUT with content-type + max size, then the client calls `complete`, and the server verifies the object (size, magic bytes) before `status=ready`. Images are re-encoded (strips EXIF/GPS) by a worker.
- Download: presigned GET (≤5 min) after a permission check on the owning record.

## 7. Integrations

| Integration | Control |
|---|---|
| Biometric devices / agents | Per-device or per-agent credential (random 256-bit, hashed), bound to gym + branch; rotate on demand; TLS required for agents; ADMS-style devices that can't do TLS/auth are only accepted on an isolated path with serial-number allow-list + IP allow-list, and this weakness is **documented per device model** |
| WhatsApp Cloud API | Verify `X-Hub-Signature-256` HMAC with app secret; verify token for subscription; dedupe by `wamid`; access tokens encrypted at rest |
| Payment provider | Webhook signature verification; amounts/state re-fetched from provider API before marking paid; never trust client "payment success" |
| Gemini | API key server-side only; minimum necessary data; outputs validated before use; no PII identifiers in prompts |
| Email/SMS | Provider credentials from env/secret store |

**Integration credentials at rest:** AES-256-GCM (`cryptography`), data key from `FOS_ENCRYPTION_KEYS` (keyring with key id → supports rotation). Credentials are never returned by the API after save (write-only fields).

## 8. Secrets management

- All secrets via environment variables / Docker secrets. `.env` files are gitignored; `.env.example` documents every variable with safe placeholders.
- Frontend receives only `NEXT_PUBLIC_*` values, which are non-secret by definition (e.g. VAPID **public** key).
- CI secret scanning (gitleaks) and a pre-commit hook.
- Production secrets live only on the VPS (root-readable env file) or in GitHub Actions secrets for deploy.

## 9. Privacy & personal data

FitnessOS processes personal data of Indian residents (assumed launch market), so it must follow the **Digital Personal Data Protection Act, 2023** and its rules as they are notified. Legal review is required before launch; this document is not legal advice.

- **Biometric data minimisation:** fingerprint/face templates are **not** collected or stored by FitnessOS. Devices keep templates locally, and we store only the device user reference + punch timestamps. Gyms remain responsible for consent at enrolment on the device. The UI captures a consent record at mapping time.
- **Sensitive fitness data** (body metrics, photos, medical notes): visible only to the member, assigned trainers and permitted staff. Never in community/leaderboards without explicit consent. Medical notes are field-encrypted.
- **Birthdays:** shown only if `show_birthday = true` (default **false**; the member opts in). Day + month only, never year/age.
- **Leaderboards:** display name (first name + initial) and metric only; members can opt out.
- **Data subject requests:** export and deletion workflows (deletion = anonymise member PII, keep financial records as legally required). Planned Phase 18.
- **Logs:** a structlog processor redacts phone, email, tokens, passwords, and Authorization/cookie headers.
- **Minors:** the member profile flags age < 18. Calculation service and AI generation return conservative/no automated targets and require trainer review (see body-metrics rules).

## 10. Audit logging

Append-only `audit_logs` (insert-only DB grant) for: auth events (login, failed login, reuse detection, password change), role/permission changes, member create/update/delete, payment record/void, membership state changes, plan publish, device credential rotation, support sessions, gym suspension/reactivation, subscription changes, data exports. Retained ≥ 1 year (configurable).

## 11. Operational security (Phase 19)

SSH key-only, non-root deploy user, UFW (22/80/443), fail2ban, unattended security upgrades, Postgres/Redis not exposed publicly (Redis with password + protected mode), container images pinned and scanned (Trivy), dependencies audited (`pip-audit`, `npm audit`) in CI, encrypted off-site backups with tested restores.

## 12. Security test plan (continuous, hardened in Phase 18)

- Tenant isolation suite (per module, mandatory to close a phase).
- Permission matrix suite.
- Auth: token expiry, wrong signature/aud/iss, refresh reuse → family revoked, lockout, reset token single-use.
- Webhook/device signature + replay tests.
- File access: presigned URL scope, foreign file IDs → 404.
- OWASP ZAP baseline scan against staging (Phase 18).
