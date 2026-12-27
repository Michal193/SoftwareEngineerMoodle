-- Test of 202612270001_team1_materials_access.sql. Run it after the migration, in the SQL Editor or psql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

do $$
declare
  staff uuid;
  student uuid;
  other_staff uuid;
  n int;
  path text;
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
  insert into public.topics (id, course_id, title) values ('rls-test-tb', 'rls-test-b', 'B topic');
  insert into storage.objects (bucket_id, name) values
    ('course-materials', 'rls-test-a/rls-test-m.pdf'),
    ('course-materials', 'rls-test-b/rls-test-mb.pdf'),
    ('course-materials', 'rls-test-old.pdf');
  -- Course B has a new material and one that was uploaded before the migration (path without a folder)
  insert into public.materials (id, course_id, title, file_name, file_url, storage_path) values
    ('rls-test-mb', 'rls-test-b', 'MB', 'mb.pdf', '', 'rls-test-b/rls-test-mb.pdf'),
    ('rls-test-old', 'rls-test-b', 'Old', 'old.pdf', '', 'rls-test-old.pdf');

  -- The course lecturer adds a topic and a material, and assigns one to the other
  perform pg_temp.login(staff);
  set local role authenticated;
  insert into public.topics (course_id, title) values ('rls-test-a', 'A topic');
  insert into public.materials (id, course_id, title, file_name, file_url, storage_path)
    values ('rls-test-m', 'rls-test-a', 'M', 'm.pdf', '', 'rls-test-a/rls-test-m.pdf');
  update public.materials set topic_id = (select id from public.topics where course_id = 'rls-test-a')
    where id = 'rls-test-m';
  get diagnostics n = row_count;
  if n <> 1 then raise exception 'FAIL: the lecturer cannot assign a topic'; end if;

  -- ... but not to a topic of another course, and she cannot change other columns or another course
  begin
    update public.materials set topic_id = 'rls-test-tb' where id = 'rls-test-m';
    raise exception 'FAIL: material assigned to a topic of another course';
  exception when insufficient_privilege then null;
  end;
  begin
    update public.materials set course_id = 'rls-test-b' where id = 'rls-test-m';
    raise exception 'FAIL: material moved to another course';
  exception when insufficient_privilege then null;
  end;
  begin
    update public.materials set storage_path = 'rls-test-b/rls-test-mb.pdf' where id = 'rls-test-m';
    raise exception 'FAIL: material pointed to another file';
  exception when insufficient_privilege then null;
  end;

  -- She knows the path of a file of course B, and tries to add it to her own course
  foreach path in array array['rls-test-b/rls-test-mb.pdf', 'rls-test-old.pdf',
                              'rls-test-a/../rls-test-b/rls-test-mb.pdf', 'rls-test-a/'] loop
    begin
      insert into public.materials (id, course_id, title, file_name, file_url, storage_path)
        values ('rls-test-steal', 'rls-test-a', 'x', 'x.pdf', '', path);
      raise exception 'FAIL: a material of course A points to %', path;
    exception when insufficient_privilege then null;
    end;
  end loop;
  select count(*) into n from storage.objects where name in ('rls-test-b/rls-test-mb.pdf', 'rls-test-old.pdf');
  if n <> 0 then raise exception 'FAIL: staff of course A can open files of course B'; end if;
  begin
    insert into public.topics (course_id, title) values ('rls-test-b', 'x');
    raise exception 'FAIL: topic created in another course';
  exception when insufficient_privilege then null;
  end;

  -- The enrolled student reads everything, and changes nothing
  perform pg_temp.login(student);
  select count(*) into n from public.materials where id = 'rls-test-m';
  if n <> 1 then raise exception 'FAIL: the student cannot see the material'; end if;
  select count(*) into n from storage.objects where name = 'rls-test-a/rls-test-m.pdf';
  if n <> 1 then raise exception 'FAIL: the student cannot open the file'; end if;
  select count(*) into n from storage.objects where name in ('rls-test-b/rls-test-mb.pdf', 'rls-test-old.pdf');
  if n <> 0 then raise exception 'FAIL: a student of course A can open files of course B'; end if;
  begin
    insert into public.topics (course_id, title) values ('rls-test-a', 'x');
    raise exception 'FAIL: student created a topic';
  exception when insufficient_privilege then null;
  end;
  begin
    insert into public.materials (id, course_id, title, file_name, file_url)
      values ('rls-test-x', 'rls-test-a', 'x', 'x', '');
    raise exception 'FAIL: student created a material';
  exception when insufficient_privilege then null;
  end;
  update public.materials set topic_id = null where id = 'rls-test-m';
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FAIL: student changed a material'; end if;

  -- Members of course B keep access to their own files, new and old, and see nothing of course A
  perform pg_temp.login(other_staff);
  select count(*) into n from storage.objects where name in ('rls-test-b/rls-test-mb.pdf', 'rls-test-old.pdf');
  if n <> 2 then raise exception 'FAIL: the lecturer of course B lost access to her files'; end if;
  select (select count(*) from public.materials where id = 'rls-test-m')
       + (select count(*) from public.topics where course_id = 'rls-test-a')
       + (select count(*) from storage.objects where name = 'rls-test-a/rls-test-m.pdf') into n;
  if n <> 0 then raise exception 'FAIL: another course can read the content'; end if;

  -- ... and so does a student of course B
  reset role;
  update public.course_memberships set course_id = 'rls-test-b' where user_id = student and course_id = 'rls-test-a';
  perform pg_temp.login(student);
  set local role authenticated;
  select count(*) into n from storage.objects where name in ('rls-test-b/rls-test-mb.pdf', 'rls-test-old.pdf');
  if n <> 2 then raise exception 'FAIL: a student of course B cannot open its files'; end if;

  -- A blocked lecturer loses access immediately
  reset role;
  update public.profiles set status = 'blocked' where id = staff;
  perform pg_temp.login(staff);
  set local role authenticated;
  select count(*) into n from public.materials where id = 'rls-test-m';
  if n <> 0 then raise exception 'FAIL: a blocked lecturer still reads the material'; end if;
  begin
    insert into public.topics (course_id, title) values ('rls-test-a', 'y');
    raise exception 'FAIL: a blocked lecturer created a topic';
  exception when insufficient_privilege then null;
  end;

  -- anon has no access
  set local role anon;
  begin
    perform 1 from public.materials;
    raise exception 'FAIL: anon can read materials';
  exception when insufficient_privilege then null;
  end;

  reset role;
  raise notice 'team1 materials access test: PASSED';
end $$;

rollback;
