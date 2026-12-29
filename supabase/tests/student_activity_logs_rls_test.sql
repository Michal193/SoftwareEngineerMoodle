-- RLS test for public.student_activity_logs.
-- Run after 004_profiles.sql, 008_student_activity_logs.sql,
-- 202612140002_course_memberships.sql, and 009_student_activity_lecturer_read.sql.
-- Result: "Success. No rows returned" means all checks passed.
-- All users, memberships, and activity rows are rolled back.

do $$
declare
  lecturer_id uuid := gen_random_uuid();
  assistant_id uuid := gen_random_uuid();
  student_a_id uuid := gen_random_uuid();
  student_a2_id uuid := gen_random_uuid();
  student_b_id uuid := gen_random_uuid();
  outsider_id uuid := gen_random_uuid();
  course_a text := 'activity-rls-' || gen_random_uuid()::text || '-a';
  course_b text := 'activity-rls-' || gen_random_uuid()::text || '-b';
  student_a_row bigint;
  student_a2_row bigint;
  student_b_row bigint;
  n int;
  ok boolean;
begin
  begin
    -- The profile trigger creates active student profiles for these test users.
    insert into auth.users (id, email, raw_user_meta_data) values
      (lecturer_id, lecturer_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'Lecturer',
          'national_id', '900000081')),
      (assistant_id, assistant_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'Assistant',
          'national_id', '900000086')),
      (student_a_id, student_a_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'StudentA',
          'national_id', '900000082')),
      (student_a2_id, student_a2_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'StudentA2',
          'national_id', '900000083')),
      (student_b_id, student_b_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'StudentB',
          'national_id', '900000084')),
      (outsider_id, outsider_id::text || '@activity-rls.test',
        jsonb_build_object('first_name', 'Test', 'last_name', 'Outsider',
          'national_id', '900000085'));

    update public.profiles set role = 'lecturer' where id = lecturer_id;
    update public.profiles set role = 'teaching_assistant' where id = assistant_id;
    insert into public.course_catalog (id, title) values
      (course_a, 'Activity RLS A'),
      (course_b, 'Activity RLS B');
    insert into public.course_memberships (course_id, user_id, role) values
      (course_a, lecturer_id, 'lecturer'),
      (course_a, assistant_id, 'teaching_assistant'),
      (course_a, student_a_id, 'student'),
      (course_a, student_a2_id, 'student'),
      (course_b, student_b_id, 'student');

    insert into public.student_activity_logs
      (student_id, course_id, activity_type)
    values (student_a_id::text, course_a, 'course_view')
    returning id into student_a_row;
    insert into public.student_activity_logs
      (student_id, course_id, activity_type)
    values (student_a2_id::text, course_a, 'material_view')
    returning id into student_a2_row;
    insert into public.student_activity_logs
      (student_id, course_id, activity_type)
    values (student_b_id::text, course_b, 'course_view')
    returning id into student_b_row;

    -- A student sees only her own rows, even in a course with other students.
    perform set_config('request.jwt.claims',
      json_build_object('sub', student_a_id, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', student_a_id::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs where course_id = course_a;
    if n <> 1 then
      raise exception 'FAIL 1: a student should see only her own row in course A, saw %', n;
    end if;
    select count(*) into n from public.student_activity_logs where id = student_a2_row;
    if n <> 0 then
      raise exception 'FAIL 1: a student saw another student''s row';
    end if;
    select count(*) into n from public.student_activity_logs where id = student_b_row;
    if n <> 0 then
      raise exception 'FAIL 1: a student saw activity from another course';
    end if;

    ok := false;
    begin
      insert into public.student_activity_logs
        (student_id, course_id, activity_type)
      values (student_b_id::text, course_a, 'course_view');
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 2: a student was able to insert activity for another student';
    end if;

    ok := false;
    begin
      update public.student_activity_logs set course_id = 'changed'
        where id = student_a_row;
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 3: a student was able to update activity (% rows)', n;
    end if;

    ok := false;
    begin
      delete from public.student_activity_logs where id = student_a_row;
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 4: a student was able to delete activity (% rows)', n;
    end if;
    reset role;

    -- An active lecturer sees every activity row in her assigned course only.
    perform set_config('request.jwt.claims',
      json_build_object('sub', lecturer_id, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', lecturer_id::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs where course_id = course_a;
    if n <> 2 then
      raise exception 'FAIL 5: the course A lecturer should see 2 rows, saw %', n;
    end if;
    select count(*) into n from public.student_activity_logs where id = student_b_row;
    if n <> 0 then
      raise exception 'FAIL 5: the course A lecturer saw activity from course B';
    end if;
    select count(*) into n from public.student_activity_logs
      where student_id = student_a_id::text and course_id = course_a;
    if n <> 1 then
      raise exception 'FAIL 5: the course A lecturer could not read the student row';
    end if;
    reset role;

    -- A student enrolled only in course B and an unenrolled user see no course A data.
    perform set_config('request.jwt.claims',
      json_build_object('sub', student_b_id, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', student_b_id::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs where course_id = course_a;
    if n <> 0 then
      raise exception 'FAIL 6: a non-lecturer from course B saw course A activity';
    end if;
    reset role;

    perform set_config('request.jwt.claims',
      json_build_object('sub', assistant_id, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', assistant_id::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs where course_id = course_a;
    if n <> 0 then
      raise exception 'FAIL 7: a teaching assistant saw course A student activity';
    end if;
    reset role;

    perform set_config('request.jwt.claims',
      json_build_object('sub', outsider_id, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', outsider_id::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs;
    if n <> 0 then
      raise exception 'FAIL 8: an unenrolled user saw activity rows, saw %', n;
    end if;
    reset role;

    raise exception 'RLS_TESTS_PASSED';
  exception when others then
    if sqlerrm <> 'RLS_TESTS_PASSED' then
      raise;
    end if;
  end;
end $$;
