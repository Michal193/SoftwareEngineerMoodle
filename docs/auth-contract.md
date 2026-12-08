# Login integration — #202, #203, #237

Status: frontend and fail-closed HTTP endpoint implemented; real authentication and persistent lockout adapter not implemented. This is an integration contract, not a claim of working authentication.

## HTTP contract (implementation decision)
POST /api/core/auth/login
Request: {"username": "...", "password": "..."}
Success 200: {"access_token": "<real provider token>", "token_type": "bearer", "expires_in": 3600, "user": {"id": "<uuid>", "username": "...", "role": "student"}}
expires_in comes from the provider, not a hard-coded value.
Role mapping: student = סטודנט; lecturer = מרצה; teaching_assistant = מתרגל; admin = אדמין.
401/403: generic credential error; UI text: שם משתמש או סיסמה שגויים.
Other errors, missing endpoint, malformed success and connection failures show service unavailable; never navigate to home.
Passwords and tokens must not be logged or stored in browser storage. Session currently lives only in React memory; reload clears it. The home view is a placeholder, not a protected route. Role-based navigation and server-side authorization remain #238/#240/#249.

## Ownership
Adi: frontend/src/features/auth/LoginForm.jsx, login.js; backend-core/app/api/auth_routes.py, app/services/auth_service.py, app/data/auth_repository.py and corresponding tests when #203 starts. Adi integrates App.jsx and app/main.py.
Yael Bloch: backend-core/app/data/role_repository.py, app/services/role_service.py, tests/test_roles.py, supabase/002_user_roles.sql. Do not edit shared integration files or Adi files. Reserve migration 003 for Adi lockout work.
Yael interface: role_service.get_user_role(access_token: str, user_id: str) -> str. Validate identity against the provider before querying the role. Fail closed on missing/invalid role. Roles must be administrator-controlled; users cannot assign their own role through metadata or RLS writes. Use the authenticated user token for RLS, never service_role.
Yael must inspect the actual existing Supabase schema before writing a migration. No existing user/profile schema is present in this checkout. Do not guess a table or create a parallel users table. If schema is unavailable, prepare service/data tests first and report the missing schema. SQL requires RLS and safe reruns; do not apply remote migrations in this task.

## Verified Azure requirements
#72/#202: username and password, database authentication, exact generic error, home after success, target <=2 seconds.
#203: persistent failed attempt count, lock after 3 failures. Lock duration/unlock policy and username-to-provider identity mapping are not specified; resolve before implementing those policies.
#94/#237: role from database/session; four roles above. English role identifiers and HTTP schema above are integration choices.
#202 remains Active. #203 started and saved as Active. #237 was not started by this assistant.

## Branch and validation
Current branch dev/adi, base e910c97. Local remote tracking branch origin/dev/Yael-Bloch exists and #237 is assigned to Yael Bloch. Fresh remote verification failed because .git writes are denied. Yael must verify her own checkout before editing; do not switch branches in Adi workspace.
Write probe created and removed. git diff --check passed. Node/npm unavailable; Docker socket inaccessible. No build, browser UI or real authentication validation completed. Fetch/merge failed due to restricted .git; update from main before committing through an authorized environment.

## AI usage — prompt + review
Prompt: implement #202 in small steps, preserve infrastructure screen, verify Azure, coordinate with Yael without touching .env.
Generated: accessible login form, API adapter, in-memory success view, preserved infrastructure component, shared API/ownership contract.
Review performed: read CLAUDE.md and Azure #202/#203/#237/#72/#94; checked write access, branch, diff whitespace, and preservation of infrastructure component. No .env access. Student review pending: build, form/error behavior, infrastructure screen, real authentication and timing after #203 integration.

## #203 first increment
Added POST /api/core/auth/login, request validation with redacted password representation, service/repository boundary, and explicit 503 until real authentication plus persistent atomic lockout is connected. No actual login, failed-attempt persistence or lockout is implemented yet. Added two HTTP pytest cases; not run because pytest is unavailable locally and Docker is inaccessible. Python syntax and three direct service checks passed; diff check passed. User confirmed frontend rendering and service-unavailable behavior before this increment.
AI prompt: continue implementation. Generated backend boundary and HTTP tests. Review: static syntax, fail-closed behavior, blank username rejection, trimming username while preserving password, threshold 3 forwarded. Pending student review: run docker compose exec backend-core pytest -q.

## #220 registration increment
Azure #220 saved Active; #70 verified: full name/email/password, >=8 characters with letters and numbers, confirmation and return to login. Added real Supabase Auth signup adapter (not exercised against live service); no remote users created during development. Public POST /api/core/auth/register accepts full_name, email, password only; rejects extra role fields. Returns 202 {status: accepted, message: ...} for provider acceptance and recognized duplicates. This response is deliberately not proof a new user was created, and must not be used as an import created-count. Known provider codes user_already_exists/email_exists are concealed; other upstream failures return sanitized 503. Role provision/profile schema remain Yael integration work. Full name is sent in Auth user metadata and must never be used for authorization. Signup does not return or retain a session.
No registration UI yet (#218 remains New). Actual Supabase signup configuration/email verification and duplicate behavior require integration validation. Password validation supports Unicode letters/decimal digits, minimum 8, maximum 1024; passwords are not trimmed. Added mocked HTTP/provider tests, not run locally. Python syntax and four service checks passed; git diff --check passed. Previous 5 Docker tests passed per user screenshot before this increment.
AI prompt: continue and update started tasks in Azure. Generated registration policy, provider adapter, endpoint and tests. Reviewed Azure requirements and local checks; student should run docker compose exec backend-core pytest -q. Real account creation is unverified and #220 remains Active.

## #218 registration form
Saved Active in Azure after reading task description. Added RegisterForm.jsx and register.js and integrated registration navigation in App.jsx. Requires full name, valid browser email, and password policy matched to the server (Unicode letters/decimal digits, 8–1024 code points). Disables inputs during submission and prevents duplicate submissions. Only explicit 202 accepted response returns to login with a generic acceptance notice. This does not claim that a new account exists; provider may conceal duplicates. Clears password after an attempt; no browser persistence. Login and infrastructure screens retained.
Verification: JavaScript policy/API checks executed successfully with injected responses (valid/invalid passwords, accepted payload, rejected statuses, malformed response), without network calls; diff whitespace check passed. UI rendering/build and live signup remain pending. Previous backend Docker result supplied by user: 13 passed, one dependency deprecation warning.
AI prompt: implement #218. Generated form, API adapter and screen integration. Review: policy/error behavior through direct JavaScript checks. Student review: refresh UI, navigate registration/login/infra, test required and weak-password validation; use a designated test account for actual signup and verify in Supabase. No .env read or edit, no push or merge.

## Verification and progress — 2026-12-01
44 backend-core tests passed in local Python 3.13 (one third-party deprecation warning). 20 frontend API/policy tests passed using Node 24. Production build succeeded (Vite 5.4.21, 38 modules); invoked programmatically with envDir:false to prevent .env loading. Added npm test and frontend/.gitignore for dependency/build output. Browser verified disabled empty login/registration buttons, weak-password rejection, and preserved infrastructure screen. Backend services were offline; no live login/profile or <=2-second end-to-end measurement completed. A temporary frontend-only server is running on localhost:3000; sandbox denied process termination, so it must be stopped before Docker binds the same port.
#204 and #207 were saved Active earlier today. #202/#203/#218/#220 remain Active. Attempt to close #218 was blocked by automatic approval review because Active updates were expressly authorized; no Closed update succeeded.
Profile service/API/UI validates caller identity through Supabase Auth, allows only mobile updates, rejects protected fields, and sanitizes validation errors. Private responses use no-store. Profile data adapter intentionally returns unavailable until shared schema is confirmed. Password-provider adapter and transaction-based lockout workflow tested separately, not wired to production. Lockout tests use a test-only transactional fake; they do not prove database persistence or concurrency. Canonical account ID is used for locking, resolved email for provider login.
AI usage: asked to continue all assigned work and proceed on schema-independent parts. Generated profile boundary/UI, provider/lockout code, credential-leak prevention, cancellation/expiry behavior and tests. Reviewed 44 backend + 20 frontend checks, build and browser validation. No new external account created. Student previously confirmed live signup and email verification.

## Interaction regression tests
Added 12 isolated React component tests (32 frontend tests total) and fixed same-batch duplicate profile saves. Verified pending requests are canceled on form unmount, late results cannot navigate or expire a new screen, network errors clear passwords/allow retries, protected profile fields remain read-only, and failed saves never display success. Combined with 44 backend tests: 76 passing. Production build passed without .env loading. No live-data integration or Azure completion claimed.

## Shared profiles agreement — 2026-12-02
Yael approved role literals: student, lecturer, teaching_assistant, admin.
Adi approved mandatory unique national_id stored as text, exactly 9 ASCII digits.
Registration request now requires first_name, last_name, national_id, email, password;
full_name requests are no longer accepted. Password and generic 202 response unchanged.
No institutional email domain was supplied: email syntax is validated, no guessed domain restriction.
Migration 004_profiles.sql reserves 002 for Yael roles and 003 for lockout.
New self-signups receive student/active server-side; no role/status supplied by client is trusted.
Auth insert trigger creates profile transactionally. Missing or duplicate national_id fails the transaction;
provider errors remain generic (never expose whether another person's ID exists).
Existing Auth accounts are not backfilled: complete verified personal data separately.
Profile adapter maps first_name+last_name to full_name, email to academic_email,
mobile_phone to mobile to preserve the existing profile UI contract.
SQL is prepared but NOT applied or database-tested. Apply before testing new real signups.
Import/invitation flow and privileged role/status updates still need a trusted server path;
this migration deliberately provides no anonymous privileged RPC and no service_role usage.
Yael can implement role lookup against public.profiles(id,role,status) on dev/Yael-Bloch.
Use the verified caller token, reject absent role/profile, and enforce blocked status on protected operations.
Do not create a second profiles or user_roles table or edit migration 004 in parallel.

Deployment update 2026-12-02: migration 004 applied successfully to shared Supabase after explicit
user approval. Catalog verification confirmed constraints, RLS, grants and both enabled triggers.
Earlier "NOT applied" notes describe the preparation stage and are superseded by this update.

## #203 adapter update — 2026-12-02
Production repository now wires the real provider and trusted PostgreSQL login_attempts store.
See docs/login-database-setup.md: LOGIN_DATABASE_URL must be provided privately in the launching shell;
without it login remains 503. Migration 005 deployed and permissions verified. New psycopg dependency
requires rebuild. 63 backend tests passed with substitute DB/provider; real integration unverified.
Yael-owned files unchanged; agreed profiles role/status read in trusted transaction pending her adapter.
No automatic unlock policy invented. Application endpoint lockout is not global Supabase Auth lockout.
