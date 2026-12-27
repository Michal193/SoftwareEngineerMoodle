-- Test for public.read_audit_log() (AB#213, US 84).
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql, 202612160001_audit_log.sql and
-- 202612190001_audit_log_admin_read.sql.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed (the message says what was seen).
-- The test makes its own made-up users in auth.users; the signup trigger of 004 creates
-- their profiles (as active students), and the test then makes one an admin and blocks one.
-- Everything is rolled back at the end: no user, no profile and no log row is left.
--
-- Checks:
--   1. an active admin reads the log, newest first
--   2. p_target returns only the rows about one user; p_limit and p_before page correctly
--   3. a student is refused (error 42501)
--   4. a BLOCKED admin is refused
--   5. a signed-in user with no profile is refused
--   6. no logged-in user (no JWT) is refused
--   7. anon and service_role cannot even call the function
--   8. the admin still cannot read or change the table directly

do $$
declare
  admin_id   uuid := gen_random_uuid();
  student_id uuid := gen_random_uuid();
  blocked_id uuid := gen_random_uuid();
  ghost_id   uuid := gen_random_uuid();   -- signed in, but has no profile
  n int;
  newest bigint;
  denied boolean;
  i int;
  who uuid;
  stmt text;
begin
  begin  -- everything in this block is undone by the final raise
    -- the signup trigger of 004 makes a profile (active student) for each new auth user
    insert into auth.users (id, email, raw_user_meta_data) values
      (admin_id,   'test.admin.213@example.com',   '{"first_name":"Test","last_name":"Admin","national_id":"900000001"}'),
      (student_id, 'test.student.213@example.com', '{"first_name":"Test","last_name":"Student","national_id":"900000002"}'),
      (blocked_id, 'test.blocked.213@example.com', '{"first_name":"Test","last_name":"Blocked","national_id":"900000003"}');
    update public.profiles set role = 'admin' where id in (admin_id, blocked_id);
    update public.profiles set status = 'blocked' where id = blocked_id;

    -- 3 log rows about the student (written by the trigger of AB#206)
    update public.profiles set mobile_phone = '0500000001' where id = student_id;
    update public.profiles set mobile_phone = '0500000002' where id = student_id;
    update public.profiles set mobile_phone = '0500000003' where id = student_id;

    -- 1: the active admin reads the log, newest first
    perform set_config('request.jwt.claims', json_build_object('sub', admin_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    select count(*) into n from public.read_audit_log(500) where target_user_id = student_id;
    if n <> 3 then raise exception 'FAIL 1: the admin should see the 3 rows about the student, saw %', n; end if;
    select id into newest from public.read_audit_log(1);
    if newest is distinct from (select max(id) from public.read_audit_log(500)) then
      raise exception 'FAIL 1: the first row is not the newest';
    end if;

    -- 2: only one user's rows, and paging
    select count(*) into n from public.read_audit_log(500, null, student_id);
    if n <> 3 then raise exception 'FAIL 2: p_target should give 3 rows about the student, saw %', n; end if;
    select count(*) into n from public.read_audit_log(2, null, student_id);
    if n <> 2 then raise exception 'FAIL 2: p_limit 2 gave % rows', n; end if;
    select min(id) into newest from public.read_audit_log(2, null, student_id);
    select count(*) into n from public.read_audit_log(500, newest, student_id);
    if n <> 1 then raise exception 'FAIL 2: the page before id % should have 1 row, saw %', newest, n; end if;
    reset role;
    perform set_config('request.jwt.claims', '', true);   -- log out

    -- 3, 4, 5, 6: everyone else is refused
    for i in 3..6 loop
      who := case i when 3 then student_id when 4 then blocked_id when 5 then ghost_id else null end;
      if who is not null then
        perform set_config('request.jwt.claims', json_build_object('sub', who, 'role', 'authenticated')::text, true);
      end if;
      set local role authenticated;
      denied := false;
      begin
        perform * from public.read_audit_log();
      exception when insufficient_privilege then denied := true;
      end;
      reset role;
      perform set_config('request.jwt.claims', '', true);
      if not denied then
        raise exception 'FAIL %: % could read the log', i,
          case i when 3 then 'a student' when 4 then 'a blocked admin'
                 when 5 then 'a user with no profile' else 'no logged-in user' end;
      end if;
    end loop;

    -- 7: anon and service_role cannot call the function at all
    -- (not even reach the admin check inside it: they have no EXECUTE right)
    foreach stmt in array array['anon', 'service_role'] loop
      if has_function_privilege(stmt, 'public.read_audit_log(integer, bigint, uuid)', 'execute') then
        raise exception 'FAIL 7: % has the right to call read_audit_log', stmt;
      end if;
      execute format('set local role %I', stmt);
      denied := false;
      begin
        perform * from public.read_audit_log();
      exception when insufficient_privilege then denied := true;
      end;
      reset role;
      if not denied then raise exception 'FAIL 7: % could call read_audit_log', stmt; end if;
    end loop;

    -- 8: the admin still cannot touch the table directly
    perform set_config('request.jwt.claims', json_build_object('sub', admin_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    foreach stmt in array array[
      'select count(*) from public.audit_log',
      'delete from public.audit_log',
      'update public.audit_log set changes = ''{}''',
      'insert into public.audit_log (actor_role, action, target_user_id, changes) values (''x'', ''profile_update'', gen_random_uuid(), ''{}'')'
    ] loop
      denied := false;
      begin
        execute stmt;
      exception when insufficient_privilege then denied := true;
      end;
      if not denied then
        reset role;
        raise exception 'FAIL 8: the admin is allowed to run: %', split_part(stmt, ' ', 1);
      end if;
    end loop;
    reset role;
    perform set_config('request.jwt.claims', '', true);

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
