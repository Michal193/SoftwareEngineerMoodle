-- Test of 202612280001_team1_assignment_guidelines.sql. Run it after the migration.
-- Everything happens in one transaction that is rolled back. Needs at least 3 rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true);
$$;

do $$
declare
  users uuid[];
  n int;
begin
  select array_agg(id) into users from (select id from public.profiles order by id limit 3) p;
  if coalesce(array_length(users, 1), 0) < 3 then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  update public.profiles set role = 'lecturer', status = 'active' where id = users[1];
  update public.profiles set role = 'student', status = 'active' where id in (users[2], users[3]);
  insert into public.course_catalog (id, title) values ('guide-test-a', 'A'), ('guide-test-b', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('guide-test-a', users[1], 'lecturer'), ('guide-test-a', users[2], 'student'),
    ('guide-test-b', users[3], 'student');
  insert into storage.objects (bucket_id, name) values
    ('course-materials', 'guide-test-a/guidelines.pdf'), ('course-materials', 'guide-test-a/unlinked.pdf');
  insert into public.assignments (id, course_id, title, instructions, due_date, guidelines_storage_path)
    values ('guide-test', 'guide-test-a', 'T', 'I', now(), 'guide-test-a/guidelines.pdf');

  -- 1. Members of the course read the assignment and its file, and no other file
  for i in 1..2 loop
    perform pg_temp.login(users[i]);
    set local role authenticated;
    select count(*) into n from storage.objects where name like 'guide-test-a/%';
    if n <> 1 or not exists (select 1 from public.assignments where id = 'guide-test') then
      raise exception 'FAIL 1: member % sees % files', i, n;
    end if;
    reset role;
  end loop;

  -- 2. A student of another course reads neither
  perform pg_temp.login(users[3]);
  set local role authenticated;
  select count(*) into n from storage.objects where name like 'guide-test-a/%';
  if n <> 0 or exists (select 1 from public.assignments where id = 'guide-test') then
    raise exception 'FAIL 2: a user outside the course can read the assignment or its file';
  end if;
  reset role;

  -- 3. A lecturer cannot choose the file path herself
  perform pg_temp.login(users[1]);
  set local role authenticated;
  begin
    insert into public.assignments (id, course_id, title, instructions, due_date, created_by, guidelines_storage_path)
      values ('guide-test-2', 'guide-test-a', 'T', 'I', now(), users[1]::text, 'guide-test-b/x.pdf');
    raise exception 'FAIL 3: a user wrote the guidelines path';
  exception when insufficient_privilege then null;
  end;
  reset role;

  -- 4. Even an administrator cannot link a file of another course by mistake
  begin
    update public.assignments set guidelines_storage_path = 'guide-test-b/x.pdf' where id = 'guide-test';
    raise exception 'FAIL 4: a file of another course was linked';
  exception when check_violation then null;
  end;
end;
$$;

rollback;
