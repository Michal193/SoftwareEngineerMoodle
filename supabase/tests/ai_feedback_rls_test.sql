-- Test of 007_ai_feedback.sql. Run it after the migration, in the SQL Editor or psql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 2 rows in public.profiles.
begin;

do $$
declare
  staff_id uuid;
  student uuid;
  fid bigint;
  n int;
  r public.ai_feedback;
begin
  select id into staff_id from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff_id order by id limit 1;
  if student is null then
    raise exception 'TEST SETUP: public.profiles needs at least 2 users';
  end if;
  update public.profiles set role = 'teaching_assistant', status = 'active' where id = staff_id;
  update public.profiles set role = 'student', status = 'active' where id = student;

  -- Staff creates a draft
  perform set_config('request.jwt.claims', json_build_object('sub', staff_id, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', staff_id::text, true);
  set local role authenticated;
  insert into public.ai_feedback (student_id, assignment_id, submission_id, feedback_text)
    values (student, 'rls-test', 'rls-test-157', 'draft') returning id into fid;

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
    insert into public.ai_feedback (student_id, assignment_id, submission_id, feedback_text)
      values (student, 'rls-test', 'rls-test-157-student', 'x');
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
