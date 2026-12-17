-- Test of 202612160002_ai_feedback.sql. Run it after the migration, in the SQL Editor or psql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles.
begin;

do $$
declare
  staff_id uuid;
  student uuid;
  other_staff uuid;
  fid bigint;
  n int;
  r public.ai_feedback;
begin
  select id into staff_id from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff_id order by id limit 1;
  if student is null then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  select id into other_staff from public.profiles where id not in (staff_id, student) order by id limit 1;
  if other_staff is null then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  update public.profiles set role = 'lecturer', status = 'active' where id = other_staff;
  insert into public.course_catalog (id, title) values ('rls-test-a', 'A'), ('rls-test-b', 'B');
  delete from public.course_memberships where user_id in (staff_id, other_staff, student);
  insert into public.course_memberships (course_id, user_id, role) values
    ('rls-test-a', staff_id, 'teaching_assistant'), ('rls-test-b', other_staff, 'lecturer'),
    ('rls-test-b', student, 'student');
  update public.profiles set role = 'teaching_assistant', status = 'active' where id = staff_id;
  update public.profiles set role = 'student', status = 'active' where id = student;

  -- Staff creates a draft
  perform set_config('request.jwt.claims', json_build_object('sub', staff_id, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', staff_id::text, true);
  set local role authenticated;

  -- Staff cannot create feedback for a student who is not enrolled in the course (she is only in B)
  begin
    insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
      values (student, 'rls-test-a', 'rls-test', 'rls-test-157-not-enrolled', 'x');
    raise exception 'FAIL: feedback created for a student who is not enrolled in the course';
  exception when insufficient_privilege then null;
  end;
  -- ... nor for someone who is in the course but not as a student
  begin
    insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
      values (staff_id, 'rls-test-a', 'rls-test', 'rls-test-157-not-student', 'x');
    raise exception 'FAIL: feedback created for a course member who is not a student';
  exception when insufficient_privilege then null;
  end;

  -- Once she is enrolled in the course, the same staff can create it
  reset role;
  insert into public.course_memberships (course_id, user_id, role) values ('rls-test-a', student, 'student');
  set local role authenticated;
  insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
    values (student, 'rls-test-a', 'rls-test', 'rls-test-157', 'draft') returning id into fid;

  -- A lecturer of another course cannot read, change or create feedback in this course
  perform set_config('request.jwt.claims', json_build_object('sub', other_staff, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', other_staff::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: staff of another course sees the feedback'; end if;
  update public.ai_feedback set score = 1 where id = fid;
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FAIL: staff of another course updated the feedback'; end if;
  begin
    insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
      values (student, 'rls-test-a', 'rls-test', 'rls-test-157-other', 'x');
    raise exception 'FAIL: staff of another course created a feedback';
  exception when insufficient_privilege then null;
  end;
  perform set_config('request.jwt.claims', json_build_object('sub', staff_id, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', staff_id::text, true);

  -- Approving without a score must fail
  begin
    update public.ai_feedback set status = 'approved' where id = fid;
    raise exception 'FAIL: approved without a score';
  exception when check_violation then null;
  end;

  -- The student cannot see or change a pending draft
  perform set_config('request.jwt.claims', json_build_object('sub', student, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', student::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: student sees a pending draft'; end if;
  update public.ai_feedback set score = 100 where id = fid;
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FAIL: student updated a feedback'; end if;
  begin
    insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
      values (student, 'rls-test-a', 'rls-test', 'rls-test-157-student', 'x');
    raise exception 'FAIL: student created a feedback';
  exception when insufficient_privilege then null;
  end;

  -- Staff: reject, edit (back to pending), approve
  perform set_config('request.jwt.claims', json_build_object('sub', staff_id, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', staff_id::text, true);
  update public.ai_feedback set status = 'rejected' where id = fid;
  update public.ai_feedback set feedback_text = 'fixed', score = 88 where id = fid returning * into r;
  if r.status <> 'pending' or r.reviewed_by is not null then
    raise exception 'FAIL: an edited rejected feedback must be pending again';
  end if;
  begin
    update public.ai_feedback set reviewed_by = student where id = fid;
    raise exception 'FAIL: reviewer could be forged';
  exception when insufficient_privilege then null;
  end;
  update public.ai_feedback set status = 'approved' where id = fid returning * into r;
  if r.reviewed_by is distinct from staff_id or r.reviewed_at is null then
    raise exception 'FAIL: who/when of the approval not recorded';
  end if;
  begin
    update public.ai_feedback set score = 1 where id = fid;
    raise exception 'FAIL: approved feedback was changed';
  exception when raise_exception then
    if sqlerrm <> 'approved feedback is final' then raise; end if;
  end;

  -- The student now sees it
  perform set_config('request.jwt.claims', json_build_object('sub', student, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', student::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 1 then raise exception 'FAIL: student cannot see her approved feedback'; end if;

  -- anon has no access
  set local role anon;
  begin
    perform 1 from public.ai_feedback;
    raise exception 'FAIL: anon can read feedback';
  exception when insufficient_privilege then null;
  end;

  reset role;
  raise notice 'ai_feedback RLS test: PASSED';
end $$;

rollback;
