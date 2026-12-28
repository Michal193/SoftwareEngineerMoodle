# Trusted admin server interface — AB#265

The server verifies Supabase identity and uses private database functions via a restricted application role. It exposes the duplicate-check, per-row import and audit read endpoints; existing CSV routes remain separate. Mount Core-only secrets through docker-compose.admin.yml. Configure the approved password setup redirect, email provider, and restricted PostgreSQL login.

The migration was applied manually to QA under the previous filename 202612270001_core_admin.sql. The new filename 202612280101_core_admin.sql avoids the migration version collision with team 1 in the updated base. Its SQL content is unchanged. Confirm actual migration history and review before any additional application.

QA function checks confirmed that only the active synthetic administrator is accepted among the five fixtures. Real Core endpoint and CSV/invitation tests are still pending because the running Core lacks these routes and the dedicated login is NOLOGIN. No production activation.
