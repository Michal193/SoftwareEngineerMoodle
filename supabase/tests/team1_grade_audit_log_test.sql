-- Test of 202612270003_team1_grade_audit_log.sql. Run it after the migration, in the SQL Editor or psql.
-- "team1 grade audit log test: PASSED" / no error -> everything passed. "FAIL ..." -> what broke.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles.
-- To check that the migration is safe to re-run: run it twice, then run this test.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

-- Runs a statement as the current role. True only when the database refuses it for lack of permission.
create function pg_temp.refused(p_sql text) returns boolean language plpgsql as $$
begin
  execute p_sql;
  return false;
exception when insufficient_privilege then return true;
end $$;

do $$
declare
  admin uuid;
  staff uuid;
  student uuid;
  first_id bigint;
  r public.grade_audit_logs;
  n int;
  stmt text;
  who text;
  save_sql constant text := 'select public.log_grade_save(''gal-s'', ''gal-a'', ''x'', null, 1, null, null)';
begin
  select id into admin from public.profiles order by id limit 1;
  select id into staff from public.profiles where id <> admin order by id limit 1;
  select id into student from public.profiles where id not in (admin, staff) order by id limit 1;
  if student is null then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  update public.profiles set role = 'admin', status = 'active' where id = admin;
  update public.profiles set role = 'lecturer', status = 'active' where id = staff;
  update public.profiles set role = 'student', status = 'active' where id = student;
  insert into public.course_catalog (id, title) values ('gal-c', 'A'), ('gal-other', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('gal-c', staff, 'lecturer'), ('gal-c', student, 'student');
  insert into public.assignments (id, course_id, title, instructions, due_date) values
    ('gal-a', 'gal-c', 'T', 'I', now()), ('gal-b', 'gal-other', 'T', 'I', now());

  -- 1: every save is logged, with the grader from the token and the time from the database.
  -- Called here as the owner, the way the save function of AB#279 will call it.
  perform pg_temp.login(staff);
  first_id := public.log_grade_save('gal-s', 'gal-a', student::text, null, 80, null, 'good');
  perform public.log_grade_save('gal-s', 'gal-a', student::text, 80, 80, 'good', 'very good');
  perform public.log_grade_save('gal-s', 'gal-a', student::text, 80, 80, 'very good', 'very good');
  select * into r from public.grade_audit_logs where id = first_id;
  if r.actor_user_id is distinct from staff or r.student_id <> student::text or r.previous_grade is not null
     or r.new_grade <> 80 or r.new_feedback <> 'good' or r.created_at is distinct from now() then
    raise exception 'FAIL 1: wrong log row: %', r;
  end if;
  if (select array_agg(action order by id) from public.grade_audit_logs where submission_id = 'gal-s')
     is distinct from array['grade_change', 'feedback_change', 'resave'] then
    raise exception 'FAIL 1: wrong actions';
  end if;

  -- 2: only staff of the assignment's course can be logged as graders
  if not pg_temp.refused(replace(save_sql, 'gal-a', 'gal-b')) then
    raise exception 'FAIL 2: a lecturer was logged in a course that is not hers';
  end if;
  perform pg_temp.login(student);
  if not pg_temp.refused(save_sql) then raise exception 'FAIL 2: a student was logged as a grader'; end if;
  perform set_config('request.jwt.claims', '', true), set_config('request.jwt.claim.sub', '', true);
  if not pg_temp.refused(save_sql) then raise exception 'FAIL 2: a save without a user was logged'; end if;

  -- 3: append-only, even for the owner of the table
  foreach stmt in array array[
    'update public.grade_audit_logs set new_grade = 100 where submission_id = ''gal-s''',
    'delete from public.grade_audit_logs where submission_id = ''gal-s''',
    'truncate public.grade_audit_logs'] loop
    if not pg_temp.refused(stmt) then raise exception 'FAIL 3: allowed: %', stmt; end if;
  end loop;

  -- 4: an active admin reads the log
  perform pg_temp.login(admin);
  set local role authenticated;
  select count(*) into n from public.grade_audit_logs where submission_id = 'gal-s';
  reset role;
  if n <> 3 then raise exception 'FAIL 4: the admin sees % rows instead of 3', n; end if;

  -- 5: the grader, the student and a blocked admin see nothing
  update public.profiles set status = 'blocked' where id = admin;
  for who in select unnest(array[staff, student, admin]) loop
    perform pg_temp.login(who::uuid);
    set local role authenticated;
    select count(*) into n from public.grade_audit_logs;
    reset role;
    if n <> 0 then
      raise exception 'FAIL 5: a % who is not an active admin reads the log',
        (select role from public.profiles where id = who::uuid);
    end if;
  end loop;
  update public.profiles set status = 'active' where id = admin;

  -- 6: no API role writes, edits, deletes or calls the log function, admins included
  perform pg_temp.login(admin);
  foreach who in array array['authenticated', 'anon', 'service_role'] loop
    foreach stmt in array array[
      'insert into public.grade_audit_logs (submission_id, assignment_id, student_id, actor_user_id, action)
         values (''gal-s'', ''gal-a'', ''x'', gen_random_uuid(), ''resave'')',
      'update public.grade_audit_logs set new_grade = 100',
      'delete from public.grade_audit_logs',
      'truncate public.grade_audit_logs',
      save_sql] loop
      execute format('set local role %I', who);
      if not pg_temp.refused(stmt) then raise exception 'FAIL 6: % may run: %', who, stmt; end if;
      reset role;
    end loop;
  end loop;
  -- Refused by missing rights, not only by the trigger or the check inside the function
  if has_function_privilege('authenticated',
       'public.log_grade_save(text,text,text,numeric,numeric,text,text)', 'execute')
     or has_table_privilege('authenticated', 'public.grade_audit_logs', 'insert, update, delete, truncate')
     or has_table_privilege('service_role', 'public.grade_audit_logs', 'select, insert, update, delete, truncate') then
    raise exception 'FAIL 6: an API role has too many rights';
  end if;

  -- 7: anon cannot read
  set local role anon;
  if not pg_temp.refused('select 1 from public.grade_audit_logs') then
    raise exception 'FAIL 7: anon can read the log';
  end if;
  reset role;

  raise notice 'team1 grade audit log test: PASSED';
end $$;

rollback;
