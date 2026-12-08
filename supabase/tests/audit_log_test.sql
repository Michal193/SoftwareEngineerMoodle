-- Test for public.audit_log (AB#206 + the basic protection of AB#213, US 84).
-- Run in Supabase -> SQL Editor AFTER 006_audit_log.sql.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed (the message says what was seen).
-- Everything is rolled back at the end: no profile is changed and no log row is left.
--
-- Checks:
--   1. a user who changes her own mobile number creates exactly one 'profile_update' row,
--      with her as the actor, the right target, and the old and new value
--   2. an update that changes nothing creates no row
--   3. blocking a user creates a 'status_change' row
--   4. a logged-in user cannot read the log
--   5. a logged-in user cannot write, change or delete log rows
--   6. the anon role cannot read the log
--   7. even the backend (service_role) cannot change or delete log rows

do $$
declare
  owner_id uuid;
  n int;
  ok boolean;
  row public.audit_log;
begin
  select id into owner_id from public.profiles where status = 'active' limit 1;
  if owner_id is null then
    raise exception 'TEST SETUP: public.profiles has no active user to test with';
  end if;

  begin  -- everything in this block is undone by the final raise
    -- 1: the user edits her own mobile number (like Adi's profile screen, AB#207)
    perform set_config('request.jwt.claims',
      json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    update public.profiles set mobile_phone = '0501234567-audit-test' where id = owner_id;
    reset role;

    select count(*) into n from public.audit_log
      where target_user_id = owner_id and changes -> 'mobile_phone' ->> 'new' = '0501234567-audit-test';
    if n <> 1 then
      raise exception 'FAIL 1: expected 1 log row for the mobile change, saw %', n;
    end if;
    select * into row from public.audit_log
      where target_user_id = owner_id order by id desc limit 1;
    if row.action <> 'profile_update' or row.actor_id is distinct from owner_id
       or row.actor_role <> 'authenticated' or row.created_at is null then
      raise exception 'FAIL 1: wrong log row: action=%, actor=%, role=%', row.action, row.actor_id, row.actor_role;
    end if;

    -- 2: same value again -> nothing to log
    select count(*) into n from public.audit_log;
    update public.profiles set mobile_phone = mobile_phone where id = owner_id;
    if (select count(*) from public.audit_log) <> n then
      raise exception 'FAIL 2: an update without a real change was logged';
    end if;

    -- 3: an admin blocks the user (like AB#209)
    update public.profiles set status = 'blocked' where id = owner_id;
    if not exists (select 1 from public.audit_log where target_user_id = owner_id
                   and action = 'status_change' and changes -> 'status' ->> 'new' = 'blocked') then
      raise exception 'FAIL 3: blocking the user was not logged as status_change';
    end if;

    -- 4 + 5: a logged-in user
    perform set_config('request.jwt.claims',
      json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
    set local role authenticated;

    ok := false;
    begin
      perform 1 from public.audit_log;
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 4: a logged-in user can read the audit log'; end if;

    ok := false;
    begin
      insert into public.audit_log (actor_role, action, target_user_id, changes)
      values ('authenticated', 'profile_update', owner_id, '{}');
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 5: a logged-in user can insert into the audit log'; end if;

    ok := false;
    begin
      delete from public.audit_log;
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 5: a logged-in user can delete from the audit log'; end if;

    -- 6: anon
    reset role;
    set local role anon;
    ok := false;
    begin
      perform 1 from public.audit_log;
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 6: the anon role can read the audit log'; end if;

    -- 7: the backend
    reset role;
    set local role service_role;
    ok := false;
    begin
      delete from public.audit_log;
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 7: service_role can delete from the audit log'; end if;

    ok := false;
    begin
      update public.audit_log set action = 'profile_update';
    exception when insufficient_privilege then ok := true;
    end;
    if not ok then raise exception 'FAIL 7: service_role can change the audit log'; end if;
    reset role;

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
