-- Test of the sign-up trigger of 004_profiles.sql (AB#317, after PR #74 / AB#280).
-- Run in Supabase -> SQL Editor after 004_profiles.sql (and 202612270004, in any order).
-- It must pass also after running 004 AGAIN, without running the other migrations again.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed.
-- The test makes its own made-up users in auth.users. Everything is rolled back at the end:
-- no user and no profile is left.
--
-- Checks:
--   1. a regular sign-up still gets a student profile
--   2. the availability monitor's user (app_metadata.machine_role) gets no profile
--   3. user_metadata cannot do the same: a sign-up that puts machine_role there still gets a profile
--   4. the trigger really has the condition (so re-running 004 keeps it)
--   5. the Storage uploader (app_metadata.storage_role, AB#51) gets no profile
--   6. user_metadata cannot do that either: storage_role there still needs the normal sign-up

do $$
declare
  student_id uuid := gen_random_uuid();
  monitor_id uuid := gen_random_uuid();
  sneaky_id  uuid := gen_random_uuid();
  uploader_id uuid := gen_random_uuid();
  claimed_id  uuid := gen_random_uuid();
begin
  begin  -- everything in this block is undone by the final raise
    insert into auth.users (id, email, raw_user_meta_data) values
      (student_id, 'test.student.317@example.com',
       '{"first_name":"Test","last_name":"Student","national_id":"900000308"}');
    -- Without the condition the trigger tries to make a profile with no name, and creating the
    -- monitor user fails altogether. Report that as check 2 instead of a confusing error.
    begin
      insert into auth.users (id, email, raw_user_meta_data, raw_app_meta_data) values
        (monitor_id, 'test.monitor.317@example.com', '{}',
         '{"machine_role":"availability_monitor"}');
    exception when check_violation or not_null_violation then
      raise exception 'FAIL 2: the trigger tried to make a profile for the availability monitor user (%)', sqlerrm;
    end;
    insert into auth.users (id, email, raw_user_meta_data) values
      (sneaky_id, 'test.sneaky.317@example.com',
       '{"first_name":"Test","last_name":"Sneaky","national_id":"900000316","machine_role":"availability_monitor"}');

    -- 1
    if not exists (select 1 from public.profiles
                   where id = student_id and role = 'student' and status = 'active') then
      raise exception 'FAIL 1: a regular sign-up did not get an active student profile';
    end if;
    -- 2
    if exists (select 1 from public.profiles where id = monitor_id) then
      raise exception 'FAIL 2: the availability monitor user got a profile';
    end if;
    -- 3
    if not exists (select 1 from public.profiles where id = sneaky_id) then
      raise exception 'FAIL 3: machine_role in user_metadata skipped the profile';
    end if;
    -- 4
    if not exists (
      select 1 from pg_trigger
      where tgrelid = 'auth.users'::regclass and tgname = 'on_auth_user_created_profile'
        and pg_get_triggerdef(oid) like '%availability_monitor%') then
      raise exception 'FAIL 4: the sign-up trigger has no availability_monitor condition';
    end if;

    -- 5
    begin
      insert into auth.users (id, email, raw_user_meta_data, raw_app_meta_data) values
        (uploader_id, 'test.uploader.317@example.com', '{}',
         '{"storage_role":"course_materials_uploader"}');
    exception when check_violation or not_null_violation then
      raise exception 'FAIL 5: the sign-up function tried to make a profile for the Storage uploader (%)', sqlerrm;
    end;
    if exists (select 1 from public.profiles where id = uploader_id) then
      raise exception 'FAIL 5: the Storage uploader got a profile';
    end if;
    -- 6: storage_role only in user_metadata, and no name -> the normal sign-up rules still apply
    begin
      insert into auth.users (id, email, raw_user_meta_data) values
        (claimed_id, 'test.claimed.317@example.com', '{"storage_role":"course_materials_uploader"}');
      raise exception 'FAIL 6: storage_role in user_metadata skipped the profile';
    exception when not_null_violation then null;  -- expected: no name, so no account
    end;

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
