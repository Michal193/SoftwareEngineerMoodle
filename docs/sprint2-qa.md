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
