# Adi implementation status — 2026-12-01

| Azure item | Status | Implementation / remaining work |
|---|---|---|
| #218 Registration form | Active | Implemented; student confirmed live signup/email verification. Build/browser validation passed. Closing blocked pending explicit approval. |
| #220 Account/password policy | Active | Supabase signup implemented; server policy/tests passed; student confirmed live signup. |
| #202 Login form/home | Active | Implemented frontend; real success awaits #203 and roles. |
| #203 Credentials/lockout | Active | Provider adapter + transactional workflow tested independently. Production endpoint still fails closed; needs trusted persistent store, username mapping, unlock policy and roles. |
| #204 Login testing | Active | 44 backend + 32 frontend tests passing (including 12 isolated React component tests). Real login/lockout/persistence/concurrency and end-to-end <=2-second timing pending integration. Test-run duration is not login latency. |
| #207 Own profile/mobile | Active | API/service/UI implemented and protected-field tests passed. Profile data/RLS/audit adapter awaits shared schema from Michal/Shira. |

## Awaited schema
Michal/Shira: schema/table name; FK to auth.users; exact full-name/national-ID/academic-email/mobile fields; RLS/audit behavior; username-to-auth identity mapping. Send SQL schema/migration only, without secrets or real records.
Yael: role table/FK and agreed values (teaching_assistant vs ta unresolved); role lookup interface and missing-role handling.
Lockout persistence must be writable only through a trusted server mechanism. Anonymous RPCs must not allow resets/unlocks. Coordinate protected endpoint account-status checks with Shira's #215.

## Assigned AI stories reviewed, not started
#74 summary generation, #77 summary detail, #78 saved summaries, #76 practice questions, #86 exam simulation, #88 explanations, #83 initial review, #85 published feedback, #87 human approval. Assigned parents: #34/#65/#53/#81. Check child task ownership before changing team code. Need core auth/roles and authorized course/submission REST APIs; current checkout only has ping/infra routes for courses. No AI implementation or Active update claimed.

## Checks
Backend: cd backend-core && python -m pytest -q
Frontend: cd frontend && npm test
Build without reading .env: cd frontend && node --input-type=module -e "import { build } from 'vite'; await build({ envDir: false });"

A temporary frontend-only preview is running on localhost:3000 (backend offline). Sandbox blocked process termination; stop this preview before starting Docker on port 3000.
No .env read/edited; no push, commit, branch switch or main merge. Branch dev/adi. Changes remain local/uncommitted. Git metadata restrictions previously blocked fetch/merge.

## Form/profile interaction tests — 2026-12-01
Added tests using react-test-renderer 18.3.1 and esbuild 0.21.5; mocks exist only in tests. Found and fixed duplicate profile PATCH requests in the same event batch by guarding submissions synchronously with a ref. Tests cover duplicate login/registration/profile submissions, request cancellation on leaving each form, late responses not navigating/logging out, network failure with retry/password clearing, protected profile fields and no false save-success notice. 32 frontend tests and 44 backend tests passed. Production build passed with envDir:false; no .env access. No external accounts/data created or changed.
Frontend test dependencies changed; for Docker tests after rebuilding: docker compose exec frontend npm test.
AI prompt: finish isolated form/profile tests while shared schema is pending. Generated regression tests; one failed on actual duplicate-save behavior before fix, then passed after fix. Student review pending: normal form navigation and error behavior after Docker rebuild. These tests do not prove real profile persistence, live login, lockout persistence or latency. #204/#207 remain Active; no Azure status change this increment.

## Shared profile implementation — 2026-12-02
#218/#220/#207 remain Active; no new task started and no Azure state change this increment.
User confirmed national_id mandatory and Yael approved the four role literals.
Implemented separate first/last names and required nine-digit text ID in UI/API/provider metadata.
Added migration 004_profiles.sql: profiles constraints, own-row SELECT, mobile-only UPDATE grants/RLS,
updated_at trigger, transactional Auth signup profile trigger assigning student/active independently of metadata.
Prepared real profile REST adapter using caller JWT; retains existing public profile response field names.
Checks: 55 backend + 33 frontend passing; Vite build passed with envDir:false.
SQL has NOT been applied or executed against PostgreSQL. Docker socket access denied by environment;
no escalation attempted. Live RLS/trigger/uniqueness/re-run verification remains required.
Login production lockout integration and import invitation mechanism remain unfinished.
Manual review after SQL deployment: signup with leading-zero 9-digit ID, profile created with matching Auth UUID,
missing/duplicate ID denied, users cannot read others or modify role/status/name/ID/email, mobile save persists.
AI prompt: proceed after role approval, require national ID. Generated schema, registration changes,
profile adapter and regression tests. Automated checks passed; student review and live database verification pending.
No .env access, no pushes/commits/merges, no changes to shared Supabase data/settings.

## Shared Supabase deployment — 2026-12-02
User explicitly approved executing prepared SQL. Applied supabase/004_profiles.sql through the SQL Editor
in SoftwareEngineerMoodleProject; dashboard returned "Success. No rows returned".
Read-only catalog verification confirmed: RLS enabled; national_id NOT NULL, UNIQUE and nine-digit CHECK;
Auth UUID FK; four approved roles and active/blocked status constraints; own-row policies;
authenticated UPDATE column grants only mobile_phone; anon SELECT false; authenticated INSERT false;
signup and updated_at triggers enabled. Existing Auth accounts were not backfilled.
No real registration/profile data was read or inserted during verification. SQL compilation/deployment and
catalog checks passed; live signup, caller-token isolation and mobile persistence tests remain pending.
AI prompt: execute approved schema now. Review: compared local migration, ran it and checked database
metadata rather than assuming success. Student next check: new complete signup and matching profile,
then real own-profile mobile persistence once login integration is ready. No task claimed Closed.

## #203 persistent login integration — 2026-12-02
#203 already Active; continued it, no new Azure task started or completion claimed.
Wired actual Supabase password provider to PostgreSQL-backed per-UUID row locking and counters.
Unknown/blocked profiles rejected; three failures lock; success resets; service failures roll back;
failed-attempt rejection commits before raising; no session returned on commit failure/identity mismatch.
Reads role/status from agreed profiles without changing Yael-owned files. Added psycopg dependency,
backend-only shell environment config, and docs/login-database-setup.md. This introduces a direct trusted
PostgreSQL data-layer connection because pre-auth anon REST must not mutate lockout state.
Applied 005_login_attempts.sql via Supabase SQL Editor and verified RLS true, anon/authenticated UPDATE false.
No credentials retrieved, .env accessed, users inserted, existing profiles read, or actual lockout attempts made.
63 backend tests passed, including 8 new repository boundary tests using substitutes. These do NOT prove
real PostgreSQL concurrency, commit behavior, persistence or successful live login. Database connection
configuration, dependency rebuild, live tests, role integration and unlock policy remain pending.
AI prompt: continue real login/lockout. Generated database adapter/migration/repository tests/config docs.
Review: tested success/reset, three failures, blocked/missing identity, outage rollback and commit/role/identity
failure; checked real table permissions. Student next: configure private DB URI locally, rebuild backend-core,
then test normal login before lockout tests on a disposable account. Never post secrets or national ID.

## #203 safe diagnosis — 2026-12-03
Continued existing Active task; no Azure status change or completion claimed.
Added scripts/diagnose_login_database.py with fixed-label output, mandatory TLS,
read-only transaction, zero-row schema access and counter privilege checks.
Missing configuration and password-placeholder checks passed using isolated test environment.
Live execution blocked: local Docker socket unavailable. No .env access, account login,
DB writes, branch changes, commits, pushes or merges. Student must run documented command
and share only diagnostic labels. AI prompt: diagnose real login outage without secrets.
Generated safe script and instructions; reviewed no secret/exception output and no writes.
Real connection, provider, RLS writes and successful login remain unverified.

## #203 connection failure classification — 2026-12-03
User diagnosis: configured=True, placeholder=False, generic connection failure.
Added fixed categories for libpq failures without SQLSTATE: DNS, timeout, refused,
network, TLS, pooler user/project, password, invalid URI and startup options.
Nine simulated exception/output checks passed, including no secret leakage.
No live connection or account login tested. Student next: rerun safe diagnostic.
AI prompt: diagnose generic database failure. Generated categorization; verified
fixed output using synthetic exceptions. No .env access or task completion.

## #203/#204 login review while awaiting DB password — 2026-12-03
Continued existing tasks reported Active; Azure not rechecked or changed this increment.
Found provider accepted float expires_in while HTTP response requires strict integer.
Malformed provider success could reset counters before response validation rejected session.
Provider now rejects non-integer expiry before counter reset. Added seven expiry cases,
plus outage with two existing failures, third-rejection commit failure rollback, and
profile becoming blocked during provider authentication. Updated stale workflow comments.
Validation: 73 backend tests passed, one dependency deprecation warning. All added
checks use substitutes: no proof of live DB locking, persistence, concurrency or latency.
No .env access, DB/account changes, branches, merges, commits or pushes.
AI prompt: review login/lockout while waiting for shared database password. Generated
provider validation fix and 10 regression cases. Reviewed strict API/provider agreement
and counter preservation. Student next: real login and mobile persistence after DB setup;
lockout testing only on disposable authorized account. No task marked complete.

## #207 profile resilience — 2026-12-03
Continued existing task reported Active; no new task or Azure update.
Added retry button after initial profile load failure; clears stale saved notice on
mobile edit and reload; rejects primitive/array profile payloads with generic error
instead of leaking a JavaScript TypeError. Added five malformed-payload cases and
two component regressions for retry and stale-success notice.
Validation blocked: npm/node unavailable on execution PATH and bundled-runtime lookup
failed. New frontend tests and envDir:false build NOT run; previous results are not
validation of this change. Student next: run npm test and no-env Vite build locally.
No .env access or real profile/database requests, no branch/commit/push/merge.
AI prompt: progress while waiting for DB password. Generated profile resilience fixes
and regression tests. Code reviewed; automated frontend validation pending.

## Frontend validation mismatch — 2026-12-03
User existing-container run: 19/20 tests passed, registration acceptance failed;
Vite build succeeded. Compose mounts src/index only, so tests/package/dependencies
remain from older image. Current suite includes 40 cases; 20-case run does not
validate current changes. Do not interpret mocked registration failure as live outage.
Next: isolated docker build from frontend context (.dockerignore excludes .env),
run tests/build in disposable containers without compose or host environment injection.
No existing service recreation, DB settings changes or task completion.

## Frontend validation confirmed — 2026-12-03
User supplied output from fresh moodle-frontend-check image: 40/40 frontend tests
passed, zero failures/skips; Vite v5.4.21 production build passed (38 modules).
Both commands ran in disposable containers with --network none; build envDir:false.
This supersedes pending frontend validation above and the stale 19/20 result.
Profile retry, stale notice clearing and malformed response regressions passed.
Backend last verified: 73 passing tests. Real DB/auth/profile persistence,
concurrency, latency and new-signup trigger checks remain pending database credentials.
No Azure task closed, no commit/push/merge.
AI prompt: validate current frontend. Review: user ran isolated image tests/build
and supplied complete successful output; live end-to-end behavior remains unverified.

## #204 authentication error privacy — 2026-12-03
User deferred push and requested continued work. Reviewed validation handler and
added four HTTP regression cases: structured password, extra role field, array
login body and invalid registration with role. Assert generic 422, no password
echo and no-store; invalid login never calls password verification.
77 backend tests passed, one dependency deprecation warning; no production change
needed. Frontend last verified 40 passing and build passed. Live checks remain pending.
AI prompt: continue before push. Generated privacy regressions; reviewed actual HTTP
responses with TestClient. No .env access, Azure closure, commit, push or merge.

## #220 registration failure review — 2026-12-03
Continued existing Active registration work; no new task or Azure completion.
Added six HTTP boundary cases: timeout, provider rate limit, database-trigger
failure response, invalid JSON, missing user and array response. All return
generic no-store 503 without password/provider diagnostic disclosure.
Added exact response equality check for signup versus explicit email duplicate,
including provider session/user data filtering. No production fix needed.
84 backend tests passed, one dependency warning. Tests use provider substitutes;
trigger execution/rollback and new-account profile creation remain unverified live.
AI prompt: continue registration review while credentials pending. Generated seven
regressions and checked actual API response status/body/headers. Student review:
after DB setup, verify fresh signup, matching Auth/profile UUID and leading-zero ID;
202 acceptance alone must not count as account creation. No .env access or push.

## #218 registration input feedback — 2026-12-03
Continued existing registration task. Replaced generic missing-fields notice with
name/length, nine ASCII-digit ID, email and password feedback. Custom form validation
uses noValidate so browser validation does not suppress Hebrew explanations; submit
remains available for invalid input feedback and disabled during request. Server
validation remains authoritative. Added six component cases asserting no network
call and actionable feedback. Node/npm/Docker unavailable to tools: new tests/build
NOT executed. Previous 40 frontend passes do not validate this increment.
AI prompt: continue implementation. Generated client-side validation and feedback
checks; code reviewed, student next: fresh isolated image tests/build then manually
check invalid email/ID feedback. No .env, DB writes, push or task completion.

## Registration and login validation — 2026-12-08

- #218/#220: an explicit Supabase duplicate code or the documented signup response
  with an empty identities list now yields HTTP 409. The form displays the requested
  Hebrew message on the email field and allows correction and retry. The user's live
  signup, email confirmation and student/active profile creation had already passed.
  Provider substitutes verified the duplicate response. The user's 10:17 screenshot
  also confirmed that the running browser displayed the exact Hebrew message after
  a duplicate-email submission, with the registration form still open.
- #202–#204: if a profile becomes blocked during password verification, login rejects
  the request and rolls back the counter reset. A regression covers preservation of
  two prior failures. The local login timing script reports the two-second threshold
  for one successful HTTP request. Its threshold and error output were tested with
  simulated responses and clock values. Live login, lockout persistence/concurrency
  and elapsed time still require the database credential being handled by the owner.
- #207: automated profile display and mobile-update checks passed. Live authenticated
  profile reads and mobile persistence still require successful login.

Validation: 93 backend tests and 47 frontend tests passed. The production frontend
build passed after the duplicate-email change with envDir disabled. Local changes
remain on dev/adi. No .env access, push or Azure status changes.

## Live login confirmed — 2026-12-08

The user reported a successful read-only database connection check and HTTP 200
from the Moodle login endpoint in a temporary FastAPI test process inside the
running Core container. The process used the actual database and Supabase Auth.
This verified one successful login with a confirmed account. The local configuration
script then installed the connection secret inside the running Core container.
Read-only diagnostics verified table access and reported INSERT/UPDATE privileges
for the attempt counter. The user's 10:41 screenshot confirmed successful login
through the browser and navigation to the home screen. The user then confirmed
the mobile save worked. Core logs show GET 200, PATCH 200 and a subsequent GET 200
on the profile endpoint.

## Login response time — 2026-12-08

One successful HTTP login against the running local Core API took 2.343 seconds.
Three read-only database probes measured connection setup at 0.540–0.828 seconds.
The lockout store now reads and locks an existing counter before trying an insert,
and writes the counter only when its value or lock state changes. Missing counters
are still inserted with conflict handling and then locked. The 97 backend tests
passed, including four store regression cases.

The user's successful retest against the running Core API took 1.610 seconds,
within the two-second target for that request.

## Live lockout — 2026-12-08

On a separate verified test account, the user reported HTTP 200 on baseline login,
two HTTP 401 responses followed by HTTP 200 for the correct password, then three
HTTP 401 responses in a row. The correct password subsequently received HTTP 401,
and the lockout check reported success. After Core was restarted and its health
endpoint returned HTTP 200, the user retried the correct password in the browser
and received the generic invalid-credentials message. Core logged HTTP 401,
confirming that the lockout persisted across restart. Concurrent attempts remain
unverified against the live database.
