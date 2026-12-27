-- Run on a local Supabase database after 004_profiles.sql,
-- 202612140002_course_memberships.sql, 008_team1_submissions.sql, and
-- 202612200001_team1_submissions_access.sql. Requires one active lecturer,
-- one active teaching assistant, and four active students in public.profiles.
begin;

do $$
declare
  lecturer uuid;
  teaching_assistant uuid;
  staff_id uuid;
  staff_ids uuid[];
  enrolled_student uuid;
  other_student uuid;
  non_member uuid;
  inactive_student uuid;
  course_a text := 'submissions-rls-' || gen_random_uuid()::text;
  course_b text := 'submissions-rls-' || gen_random_uuid()::text;
  submission_a text := gen_random_uuid()::text;
  submission_b text := gen_random_uuid()::text;
  submission_c text := gen_random_uuid()::text;
  student_ids uuid[];
  submission_count integer;
  object_count integer;
  bucket_is_private boolean;
begin
  select id into lecturer from public.profiles
    where role = 'lecturer' and status = 'active' order by id limit 1;
  select id into teaching_assistant from public.profiles
    where role = 'teaching_assistant' and status = 'active' order by id limit 1;

  select array(
    select id from public.profiles
    where role = 'student' and status = 'active'
    order by id limit 4
  ) into student_ids;
  if lecturer is null or teaching_assistant is null or cardinality(student_ids) <> 4 then
    raise exception 'Create an active lecturer, teaching assistant, and four active student profiles before running this test';
  end if;

  enrolled_student := student_ids[1];
  other_student := student_ids[2];
  non_member := student_ids[3];
  inactive_student := student_ids[4];

  select public into bucket_is_private
    from storage.buckets where id = 'submissions';
  if bucket_is_private is distinct from false then
    raise exception 'The submissions bucket must exist and remain private';
  end if;

  insert into public.course_catalog (id, title) values
    (course_a, 'Submissions RLS test A'),
    (course_b, 'Submissions RLS test B');
  insert into public.course_memberships (course_id, user_id, role) values
    (course_a, lecturer, 'lecturer'),
    (course_a, teaching_assistant, 'teaching_assistant'),
    (course_a, enrolled_student, 'student'),
    (course_a, other_student, 'student'),
    (course_a, inactive_student, 'student');
  insert into public.submissions (
    id, assignment_id, course_id, student_id, student_name, file_name, storage_path
  ) values
    (submission_a, 'assignment-a', course_a, enrolled_student::text, 'Enrolled student', 'own.pdf',
      course_a || '/' || submission_a || '.pdf'),
    (submission_b, 'assignment-a', course_a, other_student::text, 'Other student', 'other.pdf',
      course_a || '/' || submission_b || '.pdf'),
    (submission_c, 'assignment-b', course_b, other_student::text, 'Other course student', 'course-b.pdf',
      course_b || '/' || submission_c || '.pdf');
  insert into storage.objects (bucket_id, name) values
    ('submissions', course_a || '/' || submission_a || '.pdf'),
    ('submissions', course_a || '/' || submission_b || '.pdf'),
    ('submissions', course_b || '/' || submission_c || '.pdf'),
    -- No matching public.submissions row: nobody may read this file.
    ('submissions', course_a || '/orphan.pdf');

  update public.profiles set status = 'blocked' where id = inactive_student;
  staff_ids := array[lecturer, teaching_assistant];

  perform set_config('request.jwt.claims', '{"role":"anon"}', true);
  set local role anon;
  begin
    perform id from public.submissions where id = submission_a;
    raise exception 'Anonymous role must not read submissions';
  exception when insufficient_privilege then
    null;
  end;
  -- Supabase lets anon query storage.objects, so RLS answers with no rows instead of an error.
  -- An error is fine too, where anon has no access to the table at all.
  begin
    select count(*) into object_count from storage.objects where bucket_id = 'submissions';
  exception when insufficient_privilege then
    object_count := 0;
  end;
  if object_count <> 0 then
    raise exception 'Anonymous role must not read submission files';
  end if;
  reset role;

  foreach staff_id in array staff_ids loop
    perform set_config(
      'request.jwt.claims',
      json_build_object('sub', staff_id, 'role', 'authenticated')::text,
      true
    );
    set local role authenticated;
    select count(*) into submission_count
      from public.submissions where course_id = course_a;
    select count(*) into object_count
      from storage.objects
      where bucket_id = 'submissions' and name like course_a || '/%';
    if submission_count <> 2 or object_count <> 2
       or exists (select 1 from public.submissions where course_id = course_b)
       or exists (
         select 1 from storage.objects
         where bucket_id = 'submissions' and name like course_b || '/%'
       ) then
      raise exception 'Active course staff must read only their course submissions and files';
    end if;
    reset role;
  end loop;

  perform set_config(
    'request.jwt.claims',
    json_build_object('sub', enrolled_student, 'role', 'authenticated')::text,
    true
  );
  set local role authenticated;
  if (select count(*) from public.submissions where course_id = course_a) <> 1
     or not exists (
       select 1 from public.submissions where id = submission_a
     )
     or exists (
       select 1 from public.submissions where id = submission_b or id = submission_c
     )
     or (select count(*) from storage.objects
         where bucket_id = 'submissions' and name like course_a || '/%') <> 1
     or not exists (
       select 1 from storage.objects
       where bucket_id = 'submissions' and name = course_a || '/' || submission_a || '.pdf'
     )
     or exists (
       select 1 from storage.objects
       where bucket_id = 'submissions'
         and name in (
           course_a || '/' || submission_b || '.pdf',
           course_b || '/' || submission_c || '.pdf'
         )
     ) then
    raise exception 'An enrolled student must read only their own submission and file';
  end if;
  reset role;

  perform set_config(
    'request.jwt.claims',
    json_build_object('sub', non_member, 'role', 'authenticated')::text,
    true
  );
  set local role authenticated;
  if exists (select 1 from public.submissions where course_id = course_a)
     or exists (
       select 1 from storage.objects
       where bucket_id = 'submissions' and name like course_a || '/%'
     ) then
    raise exception 'A non-member must not read course submissions or files';
  end if;
  reset role;

  perform set_config(
    'request.jwt.claims',
    json_build_object('sub', inactive_student, 'role', 'authenticated')::text,
    true
  );
  set local role authenticated;
  if exists (select 1 from public.submissions where course_id = course_a)
     or exists (
       select 1 from storage.objects
       where bucket_id = 'submissions' and name like course_a || '/%'
     ) then
    raise exception 'An inactive profile must not read course submissions or files';
  end if;
  reset role;
end;
$$;

rollback;
