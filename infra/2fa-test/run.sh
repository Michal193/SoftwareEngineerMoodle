#!/bin/sh
set -eu
test "${PGHOST:-}" = 2fa-db
test "${PGDATABASE:-}" = moodle_2fa_test
psql -X -v ON_ERROR_STOP=1 -Atc 'select synthetic_only from public.moodle_2fa_synthetic_marker' | grep -qx t
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/004_profiles.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/202612270005_two_factor_profile_setting.sql
psql -X -v ON_ERROR_STOP=1 -c "insert into auth.users(id,email,raw_user_meta_data)
values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','fixture@example.invalid',
'{\"first_name\":\"Synthetic\",\"last_name\":\"Student\",\"national_id\":\"000000059\"}')"
psql -X -v ON_ERROR_STOP=1 -c "insert into storage.objects values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa')"
for file in 202612280001_email_otp_challenges 202612280002_email_2fa_rollout 202612280003_email_2fa_access_guard; do
  psql -X -v ON_ERROR_STOP=1 -f "/repo/supabase/$file.sql"
  psql -X -v ON_ERROR_STOP=1 -f "/repo/supabase/$file.sql"
done
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/email_otp_challenges_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/supabase/tests/email_2fa_access_guard_test.sql
psql -X -v ON_ERROR_STOP=1 -f /repo/infra/2fa-test/storage.sql
echo 'Synthetic email 2FA SQL checks passed.'
