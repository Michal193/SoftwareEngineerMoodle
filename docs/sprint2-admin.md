# Trusted admin server interface — AB#265

The server verifies Supabase identity and uses private database functions via a restricted application role. It exposes the duplicate-check, per-row import and audit read endpoints. The existing CSV preview and import endpoints use the same restricted repository and invitation service when `CORE_TRUSTED_IMPORT_ENABLED=true`. The `docker-compose.admin.yml` overlay enables this path and mounts the two Core-only secrets. Configure the approved password setup redirect, email provider, and restricted PostgreSQL login before enabling the path. The CSV report counts accounts with pending invitations as imported and includes a warning for each affected row.

The migration was applied manually to QA under the previous filename 202612270001_core_admin.sql. The new filename 202612280101_core_admin.sql avoids the migration version collision with team 1 in the updated base. Its SQL content is unchanged. Confirm actual migration history and review before any additional application.

QA function checks confirmed that only the active synthetic administrator is accepted among the five fixtures. Real Core endpoint and CSV/invitation tests are still pending because the running Core lacks these routes and the dedicated login is NOLOGIN. No production activation.
