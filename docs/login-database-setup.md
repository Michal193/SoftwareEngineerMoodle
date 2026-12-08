# Login database setup — #203

The Supabase Auth anon key remains in use for password verification. A separate trusted
PostgreSQL connection is needed to count failures before a caller has an authenticated JWT.
The transaction locks the login_attempts row across the provider call and commits a rejection
before returning 401. Failed provider/network/database operations roll back and return 503.

Migration 005_login_attempts.sql has been applied to the shared project. RLS is enabled;
anon and authenticated cannot update the table. 003 remains reserved, unused in this checkout;
005 follows deployed 004. No user/password/lockout data was created during deployment.

## Local configuration (user only)

For an already running local Core container, install the secret without reading
`.env` or recreating the container:

```sh
python3 backend-core/scripts/configure_local_login.py
```

Paste the Session pooler URI with its password placeholder, then enter the database
password. The script checks the connection with `SELECT 1` before installing the
secret with owner-only permissions inside the container. Core prefers this secret
to `LOGIN_DATABASE_URL` while the file exists. The secret survives a container
restart and disappears when that container is replaced.

For a new container launched from a local shell:

Use Supabase Connect -> connection string -> Session pooler for a long-running backend.
Do not send the connection string or database password in chat. Prefer a dedicated restricted
backend database login with only profiles SELECT and login_attempts SELECT/INSERT/UPDATE;
provisioning that credential/access needs a separate explicit approval. Do not use service_role.
Keep the secret out of the shared .env, which is also loaded into the frontend container.
Set it in the terminal launching Docker, using a hidden prompt (zsh):

```zsh
read -rs 'LOGIN_DATABASE_URL?Paste private database connection string: '
export LOGIN_DATABASE_URL
printf '\n'
docker compose up -d --build backend-core
unset LOGIN_DATABASE_URL
```

The URI password must be URL-encoded. The backend requires TLS. The Docker compose environment
for backend-core alone receives LOGIN_DATABASE_URL from the launching shell. Future recreations
must repeat the prompt; a missing variable deliberately leaves authentication unavailable.
Never run `docker compose config` or print container environments when diagnosing secrets.
Dependency psycopg[binary] was added; rebuilding backend-core is required.

## Manual integration checks

Safe read-only diagnosis from the repository root, without loading compose/.env:

```zsh
docker exec -i "$(docker ps --filter label=com.docker.compose.service=backend-core --format '{{.ID}}')" python - < backend-core/scripts/diagnose_login_database.py
```

Requires exactly one running backend-core container. Prints fixed labels and booleans only;
never prints URI/password/exception text. Checks TLS connection, table/column SELECT access
without fetching account rows, and INSERT/UPDATE grants in a read-only transaction.
CONNECTED_READABLE does not prove write/RLS behavior, provider availability, successful login,
persistence, concurrency or latency.

Use a disposable authorized test account, not the user's main account, for lockout tests.
First verify successful login with the existing completed profile and verified Auth email,
then GET/PATCH own mobile profile and confirm persistence. Against a separate test account,
verify two incorrect passwords, correct password resets to zero, then three incorrect attempts
lock it and a correct password stays rejected. Verify state across backend restart and concurrent
attempts. Three is the configured threshold; there is no timed/automatic unlock or reset API.
Agree unlock policy before calling #203 complete. Do not manually unlock other users.

This protects the application's login endpoint only. Supabase Auth's public password endpoint
is independently accessible; global lockout and already-issued tokens require coordinated
Supabase/Yael protected-route enforcement (#240/#249). Role/status is checked at login, not a
substitute for authorization on every protected request.

Once login works, measure one successful request against the local Backend on port 8000
from the repository root:

```sh
python3 backend-core/scripts/measure_login.py
```

Use a verified test account. The script prompts without echoing credentials, sends one
request and reports the HTTP status and elapsed time through receipt of the full response.
Only HTTP 200 within two seconds passes. The measurement covers the Backend login path,
including its database and Supabase calls. Browser rendering is outside this measurement.

Yael retains ownership of role_service/role_repository files. Until her adapter is integrated,
login reads role/status from the agreed profiles table in the trusted transaction. No custom JWT.
