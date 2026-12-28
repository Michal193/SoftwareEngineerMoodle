# Email 2FA — Sprint 2 implementation and rollout

Work items AB#244, AB#253, AB#243, AB#252 and AB#260. Status: local implementation, not activated in any cloud project. Original combined PR #69 was retained as a reference. The split stack is AB#244 → AB#243 → AB#252 → AB#253 → AB#260; all are draft candidates. Prior test results below were on the original combined branch, not a rerun on the new split base. Uncommitted changes in the main working directory also contain unrelated project/UI work; do not stage them together.

## Implemented

- Enrollment start/verify/resend and disable/status endpoints; login returns a PENDING_2FA challenge rather than a first-factor token for enrolled accounts.
- Private PostgreSQL challenges, keyed HMAC rather than plaintext OTP, 5-minute maximum challenge lifetime, five invalid attempts, 30-second resend cooldown, one active challenge per user and purpose, row locks for atomic updates and consumption. Enrollment is bound to the authenticated account/session.
- Login JWT stored encrypted in PostgreSQL using pgcrypto AES-256; provider identity and account status/role rechecked before token release. Verified sessions have an expiry and are bound to Supabase's signed session_id.
- TLS SMTP adapter; all actual credentials supplied through explicit Core-only secret files.
- Existing draft UI integrated with the API. The current working directory retains the existing design classes; draft PR keeps its prior standalone styling.
- Candidate restrictive RLS policies on existing public RLS tables and Storage, a proposed PostgREST pre-request guard, and conditional caller-token assurance checks in all four services. These changes need review with the service owners.

## Test evidence (28 December 2026)

- Dedicated PR checkout: 303 Core pytest tests passed; 3 assurance tests each in Courses, AI and Analytics.
- Working directory: 49 Node/React-renderer tests passed; Node tests on dedicated checkout also 49 passed.
- Current dedicated checkout rerun: 49 Node tests and 177 Vitest tests (23 files) passed; Vite production build succeeded using the existing isolated Node v24.12.0 runtime. Core: 303 passed; Analytics: 151 passed (including its 3 assurance tests). Courses and AI: 3 dedicated assurance tests each passed; their full suites remain blocked at collection by missing pypdf in the existing local Python environment. No dependency or system-security setting was changed.
- Isolated PostgreSQL 17 SQL runner passed in the user's terminal on 28 December 2026 (reported output: `Synthetic email 2FA SQL checks passed.`, exit code 0). The compose, migration, bootstrap and SQL test files were checked to be byte-identical in the dedicated PR checkout and working directory. This is user-provided test evidence, not a Docker run by the agent. Synthetic tests are not real Supabase Auth, SMTP, PostgREST or Storage gateway validation.

## Reproducing the passed isolated SQL test

From the dedicated checkout (or project working directory), with Docker Desktop running, run in the user's terminal:

```sh
docker compose --env-file /dev/null -f docker-compose.2fa-test.yml up --abort-on-container-exit --exit-code-from sql-tests
docker compose --env-file /dev/null -f docker-compose.2fa-test.yml down
```

The compose project has no host ports, an internal network, disposable database, and synthetic marker check. It tests migration reruns, grants, encrypted token round trip, verified and different-session RLS access, Storage RLS and the proposed pre-request guard. It does not contact the shared Supabase project.

## Rollout checklist — require review and approved QA access

1. Merge the latest main changes into the dedicated branch and review with owners of each affected service. Audit all authenticated routes, service-role operations, exposed RPCs/SQL views, Auth reset/update/refresh flows, realtime and Storage. The migration applies the restrictive policy to existing RLS tables only; new tables must also receive protection. Existing non-RLS and SECURITY DEFINER paths require the approved PostgREST hook.
2. Apply migrations 202612270005, 202612280001, 202612280002, 202612280003 to approved QA only. Verify current pgcrypto schema before applying; the migration deliberately fails if it is not extensions. Confirm the rollout row remains false. Inspect existing pre-request hook and compose it with public.core_require_email_2fa; do not overwrite an existing hook. Configuration and schema changes need approval.
3. Configure QA SMTP and two independent secret files (OTP HMAC pepper and encryption key; both at least 32 random bytes, use random textual encoding for the encryption key). Configure SMTP password as a third secret. Do not log SQL bind parameter values; they include sensitive session material. Restrict DB login role to required privileges. Use docker-compose.2fa.yml overlay and set the shared enforcement flag consistently across all four backend services after the guard is ready. No secret goes into frontend/shared .env. Keep enrollment disabled until the real QA checks are passed.
4. Test an approved synthetic student and administrator: password-only token cannot read or mutate data via Core, Courses, AI, Analytics, direct PostgREST, all protected RPCs, Storage or Realtime; OTP-verified token works with role-specific permissions; wrong/reused/expired code, resend cooldown, attempt exhaustion, different-user/session and blocked account are rejected. Assert no token in pending responses or logs. Confirm provider email and SMTP delivery with controlled mailboxes. Test credential recovery and account status changes.
5. Only after these checks and approval may an authorized DB owner enable the rollout row in QA. Do not enable production yet. Never disable the enforcement switch while accounts remain enrolled; a controlled rollout rollback requires disabling enrollment and resolving all enrolled profiles/session markers in an approved environment. Set a bounded cleanup schedule for expired encrypted pending records and verified-session markers.

## Remaining acceptance nuance

The existing password flow deliberately returns a generic invalid-credentials error for an initially blocked account and does not call the password provider on that account; this prevents unauthenticated probing. The OTP workflow returns ACCOUNT_INACTIVE if an account is blocked after an issued challenge. Agree with team owners on whether the initial blocked-account behavior should change under AB#243 and update the corresponding tests; no change to the existing policy was made.

Do not close AB#244/253/243/252/260 until provider, mail and cross-service integration checks pass (isolated SQL passed). The candidate implementation is not yet pushed or merged.
