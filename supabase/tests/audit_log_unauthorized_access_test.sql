-- Test for the shared security log: public.log_unauthorized_access() (AB#283, US 84).
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql, 202612160001_audit_log.sql,
-- 202612190001_audit_log_admin_read.sql and 202612230001_audit_log_unauthorized_access.sql.
--
-- Result: "Success. No rows returned" -> every check passed; a red "FAIL n" -> check n failed.
-- The test makes its own made-up users. Everything is rolled back at the end.
--
-- Checks:
--   1. a student's 403 is written once, with HER as actor and target, path, method, status, role
--   2. a 401 with no user (anon) is written with an empty actor and target, marked identity_verified = false
--   3. the admin sees both rows with read_audit_log()
--   4. service_role cannot call the function; anon and authenticated can
--   5. bad details are refused: status 200, path without "/", path with "?", unknown method
--   6. rate limit per user: after 30 rows in a minute, more are ignored (returns false)
--   7. rate limit without a user: after 60 rows in a minute, more are ignored
--   8. nobody can read or change the table directly (anon and authenticated)
--   9. profile edits still log as before, and a profile_update row without a target is refused

do $$
declare
  student_id uuid := gen_random_uuid();
  admin_id   uuid := gen_random_uuid();
  n int; i int; ok boolean; denied boolean; stmt text; who text;
  r public.audit_log;
begin
  begin  -- everything in this block is undone by the final raise
    insert into auth.users (id, email, raw_user_meta_data) values
      (student_id, 'test.student.283@example.com', '{"first_name":"Test","last_name":"Student","national_id":"900000201"}'),
      (admin_id,   'test.admin.283@example.com',   '{"first_name":"Test","last_name":"Admin","national_id":"900000202"}');
    update public.profiles set role = 'admin' where id = admin_id;

    -- 1: a student is refused (403); the middleware logs it with HER token
    perform set_config('request.jwt.claims', json_build_object('sub', student_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    ok := public.log_unauthorized_access(403, '/api/core/admin/ping', 'get');
    reset role;
    perform set_config('request.jwt.claims', '', true);
    if not ok then raise exception 'FAIL 1: the 403 was not written'; end if;
    select count(*) into n from public.audit_log where action = 'unauthorized_access' and actor_id = student_id;
    if n <> 1 then raise exception 'FAIL 1: expected 1 row, saw %', n; end if;
    select * into r from public.audit_log where action = 'unauthorized_access' and actor_id = student_id;
    if r.target_user_id is distinct from student_id or r.actor_role <> 'authenticated'
       or r.path <> '/api/core/admin/ping' or r.method <> 'GET'
       or r.changes ->> 'status' <> '403' or r.changes ->> 'user_role' <> 'student'
       or r.changes ->> 'identity_verified' <> 'true' then
      raise exception 'FAIL 1: wrong row: %', row_to_json(r);
    end if;

    -- 2: a 401 without a user (the middleware calls with the anon key only)
    perform set_config('request.jwt.claims', '{"role":"anon"}', true);
    set local role anon;
    ok := public.log_unauthorized_access(401, '/api/core/profile', 'PATCH');
    reset role;
    perform set_config('request.jwt.claims', '', true);
    select count(*) into n from public.audit_log
      where action = 'unauthorized_access' and actor_id is null and target_user_id is null
        and actor_role = 'anon' and path = '/api/core/profile' and method = 'PATCH' and changes ->> 'status' = '401'
        and changes ->> 'identity_verified' = 'false';
    if not ok or n <> 1 then raise exception 'FAIL 2: the anonymous 401 was not written correctly (%, %)', ok, n; end if;

    -- 3: the admin sees both
    perform set_config('request.jwt.claims', json_build_object('sub', admin_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    select count(*) into n from public.read_audit_log(500)
      where action = 'unauthorized_access' and (actor_id = student_id or (actor_id is null and path = '/api/core/profile'));
    reset role;
    perform set_config('request.jwt.claims', '', true);
    if n <> 2 then raise exception 'FAIL 3: the admin should see 2 attempts, saw %', n; end if;

    -- 4: who may call it
    if has_function_privilege('service_role', 'public.log_unauthorized_access(integer, text, text)', 'execute') then
      raise exception 'FAIL 4: service_role can call log_unauthorized_access';
    end if;
    foreach who in array array['anon', 'authenticated'] loop
      if not has_function_privilege(who, 'public.log_unauthorized_access(integer, text, text)', 'execute') then
        raise exception 'FAIL 4: % cannot call log_unauthorized_access', who;
      end if;
    end loop;

    -- 5: bad details
    set local role anon;
    foreach stmt in array array[
      $q$select public.log_unauthorized_access(200, '/x', 'GET')$q$,
      $q$select public.log_unauthorized_access(401, 'api/x', 'GET')$q$,
      $q$select public.log_unauthorized_access(401, '/x?token=secret', 'GET')$q$,
      $q$select public.log_unauthorized_access(401, '/x', 'HACK')$q$
    ] loop
      denied := false;
      begin execute stmt; exception when invalid_parameter_value then denied := true; end;
      if not denied then reset role; raise exception 'FAIL 5: accepted: %', stmt; end if;
    end loop;
    reset role;

    -- 6: rate limit per user (1 row exists from check 1)
    perform set_config('request.jwt.claims', json_build_object('sub', student_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    for i in 2..30 loop
      perform public.log_unauthorized_access(403, '/api/core/admin/ping', 'GET');
    end loop;
    ok := public.log_unauthorized_access(403, '/api/core/admin/ping', 'GET');
    reset role;
    perform set_config('request.jwt.claims', '', true);
    select count(*) into n from public.audit_log where action = 'unauthorized_access' and actor_id = student_id;
    if ok or n <> 30 then raise exception 'FAIL 6: per-user limit: returned %, rows %', ok, n; end if;

    -- 7: rate limit without a user (rows from other tests in the last minute count too)
    perform set_config('request.jwt.claims', '{"role":"anon"}', true);
    set local role anon;
    for i in 1..70 loop
      perform public.log_unauthorized_access(401, '/api/core/profile', 'GET');
    end loop;
    ok := public.log_unauthorized_access(401, '/api/core/profile', 'GET');
    reset role;
    perform set_config('request.jwt.claims', '', true);
    select count(*) into n from public.audit_log
      where action = 'unauthorized_access' and actor_id is null and created_at > now() - interval '1 minute';
    if ok or n <> 60 then raise exception 'FAIL 7: anonymous limit: returned %, rows %', ok, n; end if;

    -- 8: nobody touches the table directly
    foreach who in array array['anon', 'authenticated'] loop
      execute format('set local role %I', who);
      foreach stmt in array array[
        'select count(*) from public.audit_log',
        'delete from public.audit_log',
        'update public.audit_log set path = ''/x''',
        'insert into public.audit_log (actor_role, action, path, method, changes) values (''x'', ''unauthorized_access'', ''/x'', ''GET'', ''{}'')'
      ] loop
        denied := false;
        begin execute stmt; exception when insufficient_privilege then denied := true; end;
        if not denied then reset role; raise exception 'FAIL 8: % may run: %', who, split_part(stmt, ' ', 1); end if;
      end loop;
      reset role;
    end loop;

    -- 9: the old actions are unchanged
    update public.profiles set mobile_phone = '0500000283' where id = student_id;
    select count(*) into n from public.audit_log
      where action = 'profile_update' and target_user_id = student_id and path is null and changes ? 'mobile_phone';
    if n <> 1 then raise exception 'FAIL 9: the profile edit was not logged as before'; end if;
    denied := false;
    begin
      insert into public.audit_log (actor_role, action, target_user_id, changes) values ('x', 'profile_update', null, '{}');
    exception when check_violation then denied := true;
    end;
    if not denied then raise exception 'FAIL 9: a profile_update row without a target was accepted'; end if;

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
