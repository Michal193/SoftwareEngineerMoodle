-- Run after profiles, course memberships, assignments, and US 58 migrations.
-- Uses one active student fixture and rolls back every inserted row.
begin;

do $$
declare
  student uuid;
  test_course text := 'submission-test-' || gen_random_uuid();
  test_assignment text := 'submission-test-' || gen_random_uuid();
  late_assignment text := 'submission-test-' || gen_random_uuid();
  first_submission text := 'submission-test-' || gen_random_uuid();
  duplicate_submission text := 'submission-test-' || gen_random_uuid();
  valid_path text;
  duplicate_path text;
  late_path text;
  result public.submissions;
begin
  select id into student
  from public.profiles
  where role = 'student' and status = 'active'
  order by id
  limit 1;
  if student is null then
    raise exception 'Create an active student test account before running this test';
  end if;

  insert into public.course_catalog (id, title)
  values (test_course, 'Submission metadata test');
  insert into public.course_memberships (course_id, user_id, role)
  values (test_course, student, 'student');
  insert into public.assignments (id, course_id, title, instructions, due_date)
  values (test_assignment, test_course, 'Submission test', 'Test instructions', now() + interval '1 day'),
         (late_assignment, test_course, 'Closed assignment', 'Test instructions', now() - interval '1 minute');

  valid_path := test_course || '/' || test_assignment || '/' || student || '/valid.pdf';
  duplicate_path := test_course || '/' || test_assignment || '/' || student || '/duplicate.pdf';
  late_path := test_course || '/' || late_assignment || '/' || student || '/late.pdf';
  insert into storage.objects (bucket_id, name, metadata)
  values
    ('submissions', valid_path, jsonb_build_object('size', 8, 'mimetype', 'application/pdf')),
    ('submissions', duplicate_path, jsonb_build_object('size', 8, 'mimetype', 'application/pdf')),
    ('submissions', late_path, jsonb_build_object('size', 8, 'mimetype', 'application/pdf'));

  perform set_config(
    'request.jwt.claims',
    json_build_object('sub', student, 'role', 'authenticated')::text,
    true
  );
  set local role authenticated;

  begin
    perform public.create_assignment_submission(
      first_submission, test_course, test_assignment, student::text,
      'valid.pdf', valid_path, 9, 'application/pdf'
    );
    raise exception 'A file-size mismatch was accepted';
  exception when invalid_parameter_value then null;
  end;

  begin
    perform public.create_assignment_submission(
      first_submission, test_course, test_assignment, student::text,
      'valid.pdf', valid_path, 8, 'text/plain'
    );
    raise exception 'A content-type mismatch was accepted';
  exception when invalid_parameter_value then null;
  end;

  result := public.create_assignment_submission(
    first_submission, test_course, test_assignment, student::text,
    'valid.pdf', valid_path, 8, 'application/pdf'
  );
  if result.file_size_bytes <> 8 or result.content_type <> 'application/pdf'
     or length(btrim(result.student_name)) = 0 then
    raise exception 'Stored metadata did not match the Storage object';
  end if;

  begin
    perform public.create_assignment_submission(
      duplicate_submission, test_course, test_assignment, student::text,
      'duplicate.pdf', duplicate_path, 8, 'application/pdf'
    );
    raise exception 'A second submission was accepted';
  exception when unique_violation then
    if sqlerrm <> 'Student already submitted this assignment' then
      raise;
    end if;
  end;

  begin
    perform public.create_assignment_submission(
      duplicate_submission, test_course, late_assignment, student::text,
      'late.pdf', late_path, 8, 'application/pdf'
    );
    raise exception 'A submission after the due date was accepted';
  exception when raise_exception then
    if sqlerrm <> 'The assignment due date has passed' then
      raise;
    end if;
  end;

  reset role;
end;
$$;

rollback;
