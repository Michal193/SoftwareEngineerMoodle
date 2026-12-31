-- AB#264 regression: run with psql -X -v ON_ERROR_STOP=1 in a disposable
-- synthetic database only, after 004_profiles.sql and 202612290901_backup_reader.sql.
-- Do not reapply the backup migration after the 004 replay.
\set ON_ERROR_STOP on
\ir profile_signup_trigger_test.sql
\ir ../004_profiles.sql
\ir profile_signup_trigger_test.sql

begin;
do $$
declare
  reader_id uuid := gen_random_uuid();
  spoof_id uuid := gen_random_uuid();
  invalid_id uuid := gen_random_uuid();
begin
  insert into auth.users (id, email, raw_user_meta_data, raw_app_meta_data)
  values (reader_id, 'backup-reader-264@example.invalid', '{}',
          '{"machine_role":"backup_reader"}');
  if exists (select 1 from public.profiles where id = reader_id) then
    raise exception 'AB#264: trusted backup reader incorrectly received a profile';
  end if;
  insert into auth.users (id, email, raw_user_meta_data)
  values (spoof_id, 'backup-spoof-264@example.invalid',
          '{"machine_role":"backup_reader","first_name":"Test","last_name":"Student","national_id":"900000264"}');
  if not exists (select 1 from public.profiles
        where id = spoof_id and role = 'student' and status = 'active') then
    raise exception 'AB#264: user metadata bypassed student provisioning';
  end if;
  begin
    insert into auth.users (id, email, raw_user_meta_data)
    values (invalid_id, 'backup-invalid-264@example.invalid',
            '{"machine_role":"backup_reader"}');
    raise exception 'AB#264: user-editable machine role bypassed required profile fields';
  exception when not_null_violation then null;
  end;
end $$;
rollback;
