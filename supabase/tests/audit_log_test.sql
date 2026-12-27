-- Test for public.audit_log (AB#206 + the basic protection of AB#213, US 84).
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql and 202612160001_audit_log.sql.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed (the message says what was seen).
-- Everything is rolled back at the end: no profile is changed and no log row is left.
--
-- Between checks the JWT claims are cleared on purpose, so a check can never pass
-- because of an identity left over from the check before it.
--
-- Checks:
--   1. a user who changes her own mobile number creates exactly one 'profile_update' row,
--      with HER as the actor (actor_id + actor_role), the right target, and old/new values
--   2. an update that changes nothing creates no row
--   3. a change with no logged-in user (SQL Editor) is logged with actor_id NULL and the
--      real session user as actor_role, not a leftover identity and not the function owner
--   4. a change made for an admin (her JWT) is logged with the ADMIN as the actor,
--      not the user whose profile changed
--   4b. a change made by the backend role (service_role, no JWT) is logged as service_role
--       (skipped where service_role has no UPDATE right on profiles, as in the shared projects)
--   5. a logged-in user cannot read, insert, update, delete or truncate the log
--   6. the anon role cannot read or insert
--   7. the backend (service_role) cannot read, insert, update, delete or truncate the log

do $$
declare
  owner_id uuid;
  admin_id uuid := gen_random_uuid();   -- a made-up admin; only her id is used, in the JWT
  n int;
  start_id bigint;   -- last log row before the test: on a real database the user may already have rows
  r public.audit_log;
  denied boolean;
  stmt text;
begin
  select id into owner_id from public.profiles where status = 'active' limit 1;
  if owner_id is null then
    raise exception 'TEST SETUP: public.profiles has no active user to test with';
  end if;

  begin  -- everything in this block is undone by the final raise
    select coalesce(max(id), 0) into start_id from public.audit_log;

    -- 1: the user edits her own mobile number (like Adi's profile screen, AB#207)
    perform set_config('request.jwt.claims',
      json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    update public.profiles set mobile_phone = '0501230285' where id = owner_id;
    reset role;
    perform set_config('request.jwt.claims', '', true);   -- log out

    select count(*) into n from public.audit_log where target_user_id = owner_id and id > start_id;
    if n <> 1 then
      raise exception 'FAIL 1: expected 1 log row for the mobile change, saw %', n;
    end if;
    select * into r from public.audit_log where target_user_id = owner_id and id > start_id;
    if r.action <> 'profile_update' or r.actor_id is distinct from owner_id
       or r.actor_role <> 'authenticated'
       or r.changes -> 'mobile_phone' ->> 'new' is distinct from '0501230285'
       or r.created_at is null then
      raise exception 'FAIL 1: wrong log row: action=%, actor=%, role=%, changes=%',
        r.action, r.actor_id, r.actor_role, r.changes;
    end if;

    -- 2: same value again -> nothing to log
    select count(*) into n from public.audit_log;
    update public.profiles set mobile_phone = mobile_phone where id = owner_id;
    if (select count(*) from public.audit_log) <> n then
      raise exception 'FAIL 2: an update without a real change was logged';
    end if;

    -- 3: no logged-in user (SQL Editor). Must NOT be credited to the owner from check 1,
    --    and actor_role must be the real session user, not the trigger function's owner role.
    update public.profiles set status = 'blocked' where id = owner_id;
    select * into r from public.audit_log
      where target_user_id = owner_id and action = 'status_change' order by id desc limit 1;
    if r.id is null then
      raise exception 'FAIL 3: blocking the user was not logged as status_change';
    end if;
    if r.actor_id is not null or r.actor_role <> session_user
       or r.changes -> 'status' ->> 'old' <> 'active' or r.changes -> 'status' ->> 'new' <> 'blocked' then
      raise exception 'FAIL 3: wrong actor for a change with no logged-in user: actor=%, role=% (expected NULL, %)',
        r.actor_id, r.actor_role, session_user;
    end if;

    -- 4: an admin (her JWT) unblocks the user -> the ADMIN is the actor
    perform set_config('request.jwt.claims',
      json_build_object('sub', admin_id, 'role', 'authenticated')::text, true);
    update public.profiles set status = 'active' where id = owner_id;
    perform set_config('request.jwt.claims', '', true);   -- log out
    select * into r from public.audit_log
      where target_user_id = owner_id and action = 'status_change' order by id desc limit 1;
    if r.actor_id is distinct from admin_id or r.actor_id = owner_id
       or r.changes -> 'status' ->> 'new' <> 'active' then
      raise exception 'FAIL 4: the admin change was credited to %, expected the admin %', r.actor_id, admin_id;
    end if;

    -- 4b: the backend (service_role) with no JWT -> actor_role is service_role, not the owner.
    -- Only where service_role may update profiles at all: the team rule takes that right
    -- away in the shared projects, and then there is no such change to log (nothing to check).
    if has_table_privilege('service_role', 'public.profiles', 'UPDATE') then
      set local role service_role;
      update public.profiles set mobile_phone = '0509999999' where id = owner_id;
      reset role;
      select * into r from public.audit_log
        where target_user_id = owner_id order by id desc limit 1;
      if r.actor_id is not null or r.actor_role <> 'service_role'
         or r.changes -> 'mobile_phone' ->> 'new' is distinct from '0509999999' then
        raise exception 'FAIL 4b: a backend change was logged as actor=%, role=% (expected NULL, service_role)',
          r.actor_id, r.actor_role;
      end if;
    end if;

    -- 5, 6, 7: nobody can read or touch the log through the API or the backend
    foreach stmt in array array[
      'select 1 from public.audit_log limit 1',
      'insert into public.audit_log (actor_role, action, target_user_id, changes) values (''x'', ''profile_update'', gen_random_uuid(), ''{}'')',
      'update public.audit_log set action = ''profile_update''',
      'delete from public.audit_log',
      'truncate public.audit_log'] loop
      for r.actor_role in select unnest(array['authenticated', 'anon', 'service_role']) loop
        continue when r.actor_role = 'anon' and stmt !~ '^(select|insert)';
        if r.actor_role = 'authenticated' then
          perform set_config('request.jwt.claims',
            json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
        end if;
        execute format('set local role %I', r.actor_role);
        denied := false;
        begin
          execute stmt;
        exception when insufficient_privilege then denied := true;
        end;
        reset role;
        perform set_config('request.jwt.claims', '', true);
        if not denied then
          raise exception 'FAIL %: % is allowed to run: %',
            case r.actor_role when 'authenticated' then 5 when 'anon' then 6 else 7 end,
            r.actor_role, split_part(stmt, ' ', 1);
        end if;
      end loop;
    end loop;

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
