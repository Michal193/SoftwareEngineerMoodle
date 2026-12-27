-- Test for 202612280001_profile_inactive_status.sql (AB#247).
-- Run in Supabase -> SQL Editor AFTER the migration. Everything is rolled back at the end.
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed.
-- Checks:
--   1. a new account is created 'active' by the signup trigger
--   2. active -> inactive -> active is allowed, keeps the user's data, and is written to the audit log
--   3. an unknown status is rejected
--   4. an inactive user cannot change her own profile (existing RLS), and an active one can
do $$
declare
  user_id uuid := gen_random_uuid();
  p public.profiles;
  n int;
begin
  begin  -- undone by the final raise
    insert into auth.users (id, email, raw_user_meta_data) values
      (user_id, 'test.inactive.247@example.com',
       '{"first_name":"Test","last_name":"Inactive","national_id":"900000247"}');
    select * into p from public.profiles where id = user_id;
    if p.status is distinct from 'active' then raise exception 'FAIL 1: new account is %', p.status; end if;

    update public.profiles set status = 'inactive' where id = user_id;
    select * into p from public.profiles where id = user_id;
    if p.status <> 'inactive' or p.national_id <> '900000247' then
      raise exception 'FAIL 2: status=%, national_id=%', p.status, p.national_id;
    end if;

    perform set_config('request.jwt.claims',
      json_build_object('sub', user_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    update public.profiles set mobile_phone = '0501230247' where id = user_id;
    get diagnostics n = row_count;
    reset role;
    if n <> 0 then raise exception 'FAIL 4: an inactive user changed her profile'; end if;

    update public.profiles set status = 'active' where id = user_id;
    set local role authenticated;
    update public.profiles set mobile_phone = '0501230247' where id = user_id;
    get diagnostics n = row_count;
    reset role;
    perform set_config('request.jwt.claims', '', true);
    if n <> 1 then raise exception 'FAIL 4: an active user could not change her profile'; end if;

    select count(*) into n from public.audit_log
      where target_user_id = user_id and action = 'status_change';
    if n <> 2 then raise exception 'FAIL 2: expected 2 status_change log rows, saw %', n; end if;

    begin
      update public.profiles set status = 'suspended' where id = user_id;
      raise exception 'FAIL 3: an unknown status was accepted';
    exception when check_violation then null;
    end;

    raise exception 'ROLLBACK_OK';
  exception when others then
    if sqlerrm <> 'ROLLBACK_OK' then raise; end if;
  end;
end $$;
