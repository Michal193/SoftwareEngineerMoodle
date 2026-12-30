# Baseline login load test — AB#211

Related: [Azure AB#211](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/211). The follow-up optimization is tracked separately in AB#282.

## Baseline evidence (27 December 2026)

Docker Desktop, PostgreSQL 17 over TLS, an isolated Auth stub and 1,000 synthetic users. The measurements cover the entire response on 1,000 simultaneously started login requests. Baseline revision: `201631e` (one worker, no connection pooling).

| Requests | Success | Errors | Timeouts | Mean | p95 | p99 | Max |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 1,000 | 0% | 0 | 4.1895 s | 4.2625 s | 4.2659 s | 4.2682 s |

The baseline exceeds the 2 s target. Repeated opening of PostgreSQL TLS connections and HTTP clients per authentication request are potential bottlenecks. Connection reuse and worker sizing are evaluated in AB#282 rather than in this PR.

The figures are prior measured evidence; the split/rebased checkout requires a fresh Docker run. The provider is simulated, not real Supabase. Do not load-test a live or shared Supabase project.

## Reproduce the isolated baseline

From this branch, with Docker Desktop running:

```sh
docker build -t moodle-core-load:local ./backend-core
export CORE_LOAD_IMAGE=moodle-core-load:local
export CORE_LOAD_WORKERS=1
export LOGIN_LOAD_PASSWORD="$(openssl rand -hex 16)"
docker compose --env-file /dev/null -f docker-compose.login-load.yml run --rm load
docker compose --env-file /dev/null -f docker-compose.login-load.yml down
unset LOGIN_LOAD_PASSWORD CORE_LOAD_IMAGE CORE_LOAD_WORKERS
```

The runner prints JSON containing outcomes, error percentage, timeout count, mean, p95, p99 and maximum. The database is disposable, the network internal, and no real credentials or shared .env are loaded. The baseline intentionally does not use `--strict` because it measures the unoptimized implementation; use `--strict` for the target in AB#282.

The script also accepts `LOGIN_LOAD_TARGET=http://127.0.0.1:8000` only when the local Core is verified to point at an isolated synthetic test database containing the 1,000 fixture accounts.
