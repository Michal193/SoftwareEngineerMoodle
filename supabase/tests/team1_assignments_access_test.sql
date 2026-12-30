-- Test of 202612270002_team1_assignments_access.sql. Run it after the migration, in the SQL Editor or psql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

-- Tries to publish an assignment as the current user. False when the database refuses.
create function pg_temp.publish(p_id text, p_course text, p_author uuid, p_topic text default null)
returns boolean language plpgsql as $$
begin
  insert into public.assignments (id, course_id, topic_id, title, instructions, due_date, created_by)
    values (p_id, p_course, p_topic, 'T', 'I', now(), p_author::text);
  return true;
exception when insufficient_privilege then return false;
end $$;

do $$
declare
  staff uuid;
  student uuid;
  other_staff uuid;
  n int;
begin
  select id into staff from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff order by id limit 1;
  select id into other_staff from public.profiles where id not in (staff, student) order by id limit 1;
  if other_staff is null then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  update public.profiles set role = 'lecturer', status = 'active' where id in (staff, other_staff);
  update public.profiles set role = 'student', status = 'active' where id = student;
  insert into public.course_catalog (id, title) values ('rls-test-a', 'A'), ('rls-test-b', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('rls-test-a', staff, 'lecturer'), ('rls-test-a', student, 'student'), ('rls-test-b', other_staff, 'lecturer');
  insert into public.topics (id, course_id, title) values
    ('rls-test-ta', 'rls-test-a', 'A topic'), ('rls-test-tb', 'rls-test-b', 'B topic');

  -- The course lecturer publishes in her own course and name only
  perform pg_temp.login(staff);
  set local role authenticated;
  if not pg_temp.publish('rls-test-1', 'rls-test-a', staff, 'rls-test-ta') then
    raise exception 'FAIL: the lecturer cannot publish';
  end if;
  if pg_temp.publish('rls-test-2', 'rls-test-b', staff) then
    raise exception 'FAIL: published in another course';
  end if;
  if pg_temp.publish('rls-test-3', 'rls-test-a', other_staff) then
    raise exception 'FAIL: published in the name of another lecturer';
  end if;
  if pg_temp.publish('rls-test-4', 'rls-test-a', staff, 'rls-test-tb') then
    raise exception 'FAIL: published under a topic of another course';
  end if;

  -- The enrolled student reads, and changes nothing
  perform pg_temp.login(student);
  select count(*) into n from public.assignments where course_id = 'rls-test-a';
  if n <> 1 then raise exception 'FAIL: the student sees % assignments instead of 1', n; end if;
  if pg_temp.publish('rls-test-5', 'rls-test-a', student) then
    raise exception 'FAIL: a student published an assignment';
  end if;
  begin
    update public.assignments set title = 'x' where id = 'rls-test-1';
    raise exception 'FAIL: a student can update assignments';
  exception when insufficient_privilege then null;
  end;
  begin
    delete from public.assignments where id = 'rls-test-1';
    raise exception 'FAIL: a student can delete assignments';
  exception when insufficient_privilege then null;
  end;

  -- A lecturer of another course sees nothing
  perform pg_temp.login(other_staff);
  select count(*) into n from public.assignments where course_id = 'rls-test-a';
  if n <> 0 then raise exception 'FAIL: another course can read the assignment'; end if;

  -- A blocked lecturer loses access immediately
  reset role;
  update public.profiles set status = 'blocked' where id = staff;
  perform pg_temp.login(staff);
  set local role authenticated;
  select count(*) into n from public.assignments where course_id = 'rls-test-a';
  if n <> 0 then raise exception 'FAIL: a blocked lecturer still reads the assignment'; end if;
  if pg_temp.publish('rls-test-6', 'rls-test-a', staff) then
    raise exception 'FAIL: a blocked lecturer published an assignment';
  end if;

  -- anon has no access
  set local role anon;
  begin
    perform 1 from public.assignments;
    raise exception 'FAIL: anon can read assignments';
  exception when insufficient_privilege then null;
  end;

  reset role;
  raise notice 'team1 assignments access test: PASSED';
end $$;

rollback;
