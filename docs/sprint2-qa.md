# Sprint 2 isolated QA — AB#263

The synthetic Compose environment runs PostgreSQL 17 with no host ports, an internal network, disposable storage and a database marker guard. It prepares five fixture profiles (student, lecturer, teaching assistant, administrator, blocked student). Run:

```sh
docker compose --env-file /dev/null -f docker-compose.test.yml up --abort-on-container-exit --exit-code-from sql-tests
docker compose --env-file /dev/null -f docker-compose.test.yml down
```
28 Dec 2026, 18:17 UTC: The expanded isolated Docker SQL suite passed on the dedicated AB#263 branch. Verified synthetic Auth/profile consistency, role/status matrix, audit logging (AB#206), audit-log administrator authorization (AB#213), and unauthorized-access logging (AB#283). All tests ran against disposable PostgreSQL 17, not production or live Supabase.

## Cloud QA evidence — 28 Dec 2026

In the explicitly approved separate QA project, all five synthetic Auth accounts were confirmed and matched their profiles. Real provider sign-in and own-profile/peer isolation checks passed for all five across two runs (one lecturer password reset was needed). Moodle Core login and own-profile returned 200 for all four active roles across two runs; the blocked account returned 401 on login and 403 on protected profile access using a provider token. The latest run's lecturer password precheck failed, but the prior run returned 200. This is cumulative evidence, not a single all-green run.

The running Core lacked the AB#265 import endpoint; the separate PR for AB#265 must verify its administrative authorization and invitation flows. Cloud backup/restore is AB#264, and the actual 2FA/SMTP checks have separate work items. No production environment was modified.
## Frontend verification — AB#257

28 Dec 2026, 18:24 UTC: All 30 targeted Vitest tests passed in an isolated Node.js 20 Docker container with networking disabled: ProtectedRoute (20/20) and RoleDashboard (10/10). Role-specific dashboards and screen authorization were verified using simulated sessions. Live end-to-end login and routing against cloud QA remain unverified.

## Live QA browser verification — AB#257

28 Dec 2026, 18:57 UTC.

Environment: isolated Supabase QA project
(nujyonwfnxmrfuuftuac), synthetic accounts only.
Browser verification used the running PR #68 frontend
and the running QA-connected Core backend.

- Student: login and role-specific navigation passed.
- Lecturer: login and role-specific navigation passed.
- Teaching assistant: login and role-specific navigation passed.
- Admin: login and user-management navigation passed.
- Blocked student: login denied as expected.
- Admin user search: active and blocked synthetic
  accounts found with correct roles and statuses.
- Admin audit-log UI: not verified.
- CSV import execution: not verified.

All five account login scenarios passed cumulatively.

### QA finding — password recovery and account lockout

The lecturer remained locked after password recovery.
Database inspection confirmed failed_attempts=3,
locked=true, and an active lecturer profile.

With explicit approval, only the synthetic QA lecturer's
login-attempt counter and lock flag were reset.
Browser login subsequently succeeded.

Password recovery did not clear the Moodle lockout state.
Expected recovery behavior requires clarification.
No application code was changed to resolve this finding.

No production data was modified.

## Live QA backup and restore drill — AB#216

Date: 28 Dec 2026.
Environment: isolated Supabase QA (nujyonwfnxmrfuuftuac).
Table: public.qa_restore_drill_263.
Synthetic records only.

Results:
- Backup of 2,500 records using pagination: PASS.
- Full backup data comparison: PASS.
- Simulated table loss and schema recreation: PASS.
- Restoration of all 2,500 records: PASS.
- Original and restored checksum identical:
  15304274179bf45f5dc845b781f93383
- Repeated restore without duplicates: PASS.
- Identity sequence verification (ID 2501): PASS.
- Test table cleanup: PASS.

Timing (UTC):
- Backup: 19:13:13.002348
- Crash: 19:15:20.994507
- Recovery: 19:19:35.644835
- RTO: 4 minutes 14.65 seconds (target: 4 hours).
- RPO: 2 minutes 7.99 seconds (target: 24 hours).

Both recovery objectives were met.

Limitations:
- Backup required a temporary QA service_role key.
- Existing anon configuration cannot read protected tables.
- Restore executed through PostgreSQL via Docker after
  SQL Editor paste difficulties.
- No offsite backup was tested.
- Full system and Supabase Auth recovery were not tested.
- No production data or application code was modified.
- Temporary synthetic backup files remain outside Git.


## CSV import and authorization verification

Date: 28 Dec 2026.

Automated tests (isolated Docker containers):
- Backend CSV and reporting: 51 passed.
- Backend authorization and access control: 95 passed.
- Frontend role routing: 30 passed.
- Frontend CSV preview: 1 passed.
- Total: 177 passed, zero failures.
- Pytest warnings remain unreviewed.

Live QA verification:
- AB#205 CSV preview: PASS.
- AB#208 Duplicate detection: PASS.
  Verified duplicates within CSV and against QA database.
- AB#214 Report generation and CSV download: PASS.
- AB#212 Successful user creation: BLOCKED.

Import attempt:
- Expected: 2 created, 1 skipped, 1 rejected.
- Actual: 0 created, 1 skipped, 3 rejected.
- Both valid rows rejected due to email rate limiting.
- Database query confirmed neither new Auth account exists.
- Supabase QA email limit: 2 emails per hour.
- No rate-limit or SMTP settings were changed.

Remaining verification:
- Retry successful CSV import after quota recovery.
- Verify account creation, assigned roles and email delivery.
- Live CSV authorization and audit-log UI verification.
- Review pytest warnings.

Production was not modified.
