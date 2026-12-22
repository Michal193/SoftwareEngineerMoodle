-- Run on the local test database after the profiles, Materials, and AI migrations.
-- Uses fixture profile IDs and rolls back every inserted row.
begin;

do $$
declare
  student uuid;
  stranger uuid;
  test_course text := 'rls-test-' || gen_random_uuid();
  test_material text := 'rls-test-' || gen_random_uuid();
  demo_summary uuid := gen_random_uuid();
  course_summary uuid := gen_random_uuid();
begin
  select id into student from public.profiles
    where role = 'student' and status = 'active' order by id limit 1;
  select id into stranger from public.profiles
    where role = 'student' and status = 'active' and id <> student order by id limit 1;
  if student is null or stranger is null then
    raise exception 'Create two active student test accounts before running this test';
  end if;

  insert into public.course_catalog values (test_course, 'Test course');
  insert into public.course_memberships values (test_course, student, 'student');
  insert into public.materials(id, course_id, title, file_name, file_url)
    values (test_material, test_course, 'Test material', 'lesson.txt', 'https://test.example/lesson.txt');

  perform set_config('request.jwt.claims', json_build_object('sub', student, 'role', 'authenticated')::text, true);
  set local role authenticated;
  if not exists (select 1 from public.course_catalog where id = test_course) then
    raise exception 'The enrolled student should see the course';
  end if;
  perform public.save_demo_summary(demo_summary, '1', '101', 'Demo summary', 'short');
  perform public.save_demo_summary(demo_summary, '1', '101', 'Demo summary', 'short');
  if (select count(*) from public.saved_summaries where id = demo_summary) <> 1 then
    raise exception 'Retrying the same save should not insert another row';
  end if;
  perform public.save_course_summary(course_summary, test_course, test_material, 'Course summary', 'detailed');
  if not exists (
    select 1 from public.saved_summaries
    where id = course_summary and course_name = 'Test course' and material_name = 'Test material'
  ) then
    raise exception 'The saved summary should use canonical material names';
  end if;
  begin
    insert into public.course_memberships values (test_course, stranger, 'student');
    raise exception 'A student must not grant memberships';
  exception when insufficient_privilege then null;
  end;
  reset role;

  perform set_config('request.jwt.claims', json_build_object('sub', stranger, 'role', 'authenticated')::text, true);
  set local role authenticated;
  if exists (select 1 from public.course_catalog where id = test_course)
     or exists (select 1 from public.saved_summaries where id in (demo_summary, course_summary)) then
    raise exception 'Students must not see another student''s courses or summaries';
  end if;
  begin
    perform public.save_course_summary(gen_random_uuid(), test_course, test_material, 'Unauthorized', 'short');
    raise exception 'A student must not save a summary for an unenrolled course';
  exception when insufficient_privilege then null;
  end;
  begin
    perform public.save_demo_summary(demo_summary, '1', '101', 'Demo summary', 'short');
    raise exception 'A retry cannot claim a summary ID belonging to another student';
  exception when unique_violation then null;
  end;
  reset role;

  update public.profiles set status = 'blocked' where id = student;
  perform set_config('request.jwt.claims', json_build_object('sub', student, 'role', 'authenticated')::text, true);
  set local role authenticated;
  if exists (select 1 from public.course_catalog where id = test_course) then
    raise exception 'A blocked student must not see a course';
  end if;
  begin
    perform public.save_course_summary(gen_random_uuid(), test_course, test_material, 'Unauthorized', 'short');
    raise exception 'A blocked student must not save a new course summary';
  exception when insufficient_privilege then null;
  end;
  reset role;
end;
$$;

rollback;
