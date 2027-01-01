#!/bin/sh
set -eu
# This file is mounted read-only. PG* is provided only by isolated compose.
test "${PGDATABASE:-}" = moodle_sprint2_test
test "${PGHOST:-}" = test-db
psql -X -v ON_ERROR_STOP=1 -Atc 'select synthetic_only from public.moodle_synthetic_test_marker' | /bin/grep -qx t
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/004_profiles.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/005_login_attempts.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612140000_storage_uploader_profile.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612160001_audit_log.sql
# Mirror Supabase's server access to profiles for the existing audit test.
# This grant is confined to the synthetic test database.
psql -X -v ON_ERROR_STOP=1 -c 'grant select,update on public.profiles to service_role'
psql -X -v ON_ERROR_STOP=1 -f /repo/infra/test/seed.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/audit_log_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/sprint2_qa_matrix_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612190001_audit_log_admin_read.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/audit_log_admin_read_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612230001_audit_log_unauthorized_access.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/audit_log_unauthorized_access_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612280101_core_admin.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612280101_core_admin.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/core_admin_test.sql
# AB#265: replay each older migration separately. The enhanced trigger must
# still provision the requested role and write an audit event after each replay.
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/004_profiles.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/core_admin_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612140000_storage_uploader_profile.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/core_admin_test.sql
echo 'Synthetic SQL tests passed (this is not a live Supabase Auth test).'
