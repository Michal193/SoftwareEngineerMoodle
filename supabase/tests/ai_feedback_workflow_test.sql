-- Task 162 (US 87): end-to-end approval workflow, checked by the real RLS policies.
-- Run it in the Supabase SQL Editor (the whole file at once) or psql, after 202612160002_ai_feedback.sql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles. Success = no error.
begin;

do $$
declare
  ids uuid[];
  lecturer uuid;
  student uuid;
  classmate uuid;
  fid bigint;
  n int;
  r public.ai_feedback;
  as_lecturer text;
  as_student text;
  as_classmate text;
begin
  select array_agg(id) into ids from (select id from public.profiles order by id limit 3) p;
  if coalesce(array_length(ids, 1), 0) < 3 then
    raise exception 'TEST SETUP: public.profiles needs at least 3 users';
  end if;
  lecturer := ids[1];
  student := ids[2];
  classmate := ids[3];
  as_lecturer := json_build_object('sub', lecturer, 'role', 'authenticated')::text;
  as_student := json_build_object('sub', student, 'role', 'authenticated')::text;
  as_classmate := json_build_object('sub', classmate, 'role', 'authenticated')::text;

  update public.profiles set role = 'lecturer', status = 'active' where id = lecturer;
  update public.profiles set role = 'student', status = 'active' where id in (student, classmate);
  insert into public.course_catalog (id, title) values ('rls-test-162', 'Workflow test');
  insert into public.course_memberships (course_id, user_id, role) values
    ('rls-test-162', lecturer, 'lecturer'),
    ('rls-test-162', student, 'student'),
    ('rls-test-162', classmate, 'student');

  set local role authenticated;

  -- 1. The lecturer creates a draft. The student and a classmate do not see it.
  perform set_config('request.jwt.claims', as_lecturer, true);
  perform set_config('request.jwt.claim.sub', lecturer::text, true);
  insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text, score)
    values (student, 'rls-test-162', 'a1', 'rls-test-162-s1', 'AI draft', 60) returning id into fid;

  perform set_config('request.jwt.claims', as_student, true);
  perform set_config('request.jwt.claim.sub', student::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: student sees a pending feedback'; end if;

  -- 2. The lecturer edits the text and the score. The changes are saved.
  perform set_config('request.jwt.claims', as_lecturer, true);
  perform set_config('request.jwt.claim.sub', lecturer::text, true);
  update public.ai_feedback set feedback_text = 'Lecturer version', score = 85 where id = fid;
  select * into r from public.ai_feedback where id = fid;
  if r.feedback_text <> 'Lecturer version' or r.score <> 85 or r.status <> 'pending' then
    raise exception 'FAIL: the lecturer changes were not saved';
  end if;

  -- 3. A rejected feedback is hidden from the student too.
  update public.ai_feedback set status = 'rejected' where id = fid;
  perform set_config('request.jwt.claims', as_student, true);
  perform set_config('request.jwt.claim.sub', student::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: student sees a rejected feedback'; end if;

  -- 4. The lecturer approves. Who approved and when are recorded.
  perform set_config('request.jwt.claims', as_lecturer, true);
  perform set_config('request.jwt.claim.sub', lecturer::text, true);
  update public.ai_feedback set status = 'approved' where id = fid returning * into r;
  if r.reviewed_by is distinct from lecturer or r.reviewed_at is null then
    raise exception 'FAIL: who/when of the approval not recorded';
  end if;

  -- 5. The student sees exactly the lecturer version and cannot change it.
  perform set_config('request.jwt.claims', as_student, true);
  perform set_config('request.jwt.claim.sub', student::text, true);
  select * into r from public.ai_feedback where id = fid;
  if r.id is null or r.feedback_text <> 'Lecturer version' or r.score <> 85 then
    raise exception 'FAIL: student does not see the approved lecturer version';
  end if;
  update public.ai_feedback set score = 100 where id = fid;
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FAIL: student changed her grade'; end if;

  -- 6. A classmate in the same course never sees it.
  perform set_config('request.jwt.claims', as_classmate, true);
  perform set_config('request.jwt.claim.sub', classmate::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: classmate sees the feedback of another student'; end if;

  -- 7. A blocked lecturer loses access.
  reset role;
  update public.profiles set status = 'blocked' where id = lecturer;
  set local role authenticated;
  perform set_config('request.jwt.claims', as_lecturer, true);
  perform set_config('request.jwt.claim.sub', lecturer::text, true);
  select count(*) into n from public.ai_feedback where id = fid;
  if n <> 0 then raise exception 'FAIL: blocked lecturer still reads the feedback'; end if;

  reset role;
  raise notice 'ai_feedback workflow test: PASSED';
end $$;

rollback;
