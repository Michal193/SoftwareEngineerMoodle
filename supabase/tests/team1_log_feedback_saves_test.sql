-- Test of 202612270005_team1_log_feedback_saves.sql. Run it after the migration, in the SQL Editor or psql.
-- "team1 log feedback saves test: PASSED" / no error -> everything passed. "FAIL ..." -> what broke.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 2 rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

do $$
declare
  staff uuid;
  student uuid;
  fid bigint;
  n int;
  r public.grade_audit_logs;
  actions text[];
begin
  select id into staff from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff order by id limit 1;
  if student is null then
    raise exception 'TEST SETUP: public.profiles needs at least 2 users';
  end if;
  update public.profiles set role = 'lecturer', status = 'active' where id = staff;
  update public.profiles set role = 'student', status = 'active' where id = student;
  insert into public.course_catalog (id, title) values ('lfs-c', 'A');
  insert into public.course_memberships (course_id, user_id, role) values
    ('lfs-c', staff, 'lecturer'), ('lfs-c', student, 'student');

  -- 1: every kind of save is logged. 'free text' has no row in public.assignments, on purpose.
  perform pg_temp.login(staff);
  set local role authenticated;
  insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text)
    values (student, 'lfs-c', 'free text', 'lfs-s', 'draft') returning id into fid;
  update public.ai_feedback set feedback_text = 'draft', score = 70 where id = fid;
  update public.ai_feedback set feedback_text = 'better', score = 70 where id = fid;
  update public.ai_feedback set feedback_text = 'better', score = 70 where id = fid;
  update public.ai_feedback set status = 'rejected' where id = fid;
  update public.ai_feedback set score = 85 where id = fid; -- also goes back to 'pending'
  update public.ai_feedback set status = 'approved' where id = fid;
  reset role;

  select array_agg(action order by id) into actions
    from public.grade_audit_logs where submission_id = 'lfs-s';
  if actions is distinct from array['feedback_change', 'grade_change', 'feedback_change', 'resave',
                                    'reject', 'grade_change', 'approve'] then
    raise exception 'FAIL 1: wrong actions: %', actions;
  end if;

  -- 2: who, when, and the values before and after
  if exists (select 1 from public.grade_audit_logs where submission_id = 'lfs-s'
             and (actor_user_id <> staff or student_id <> student::text
                  or assignment_id <> 'free text' or created_at <> now())) then
    raise exception 'FAIL 2: wrong grader, student, assignment or time';
  end if;
  select * into r from public.grade_audit_logs where submission_id = 'lfs-s' order by id limit 1;
  if r.previous_grade is not null or r.previous_feedback is not null
     or r.new_grade is not null or r.new_feedback <> 'draft' then
    raise exception 'FAIL 2: wrong values for a new feedback: %', r;
  end if;
  select * into r from public.grade_audit_logs where submission_id = 'lfs-s' order by id offset 5 limit 1;
  if (r.previous_grade, r.new_grade, r.previous_feedback, r.new_feedback)
     is distinct from (70::numeric, 85::numeric, 'better'::text, 'better'::text) then
    raise exception 'FAIL 2: wrong values before and after: %', r;
  end if;

  -- 3: a refused save is not logged (approved feedback is final)
  set local role authenticated;
  begin
    update public.ai_feedback set score = 100 where id = fid;
    raise exception 'FAIL 3: approved feedback was changed';
  exception when raise_exception then
    if sqlerrm like 'FAIL%' then raise; end if;
  end;
  reset role;
  select count(*) into n from public.grade_audit_logs where submission_id = 'lfs-s';
  if n <> 7 then raise exception 'FAIL 3: % rows instead of 7', n; end if;

  -- 4: the log cannot be written -> the grade is not saved
  set local role authenticated;
  insert into public.ai_feedback (student_id, course_id, assignment_id, submission_id, feedback_text, score)
    values (student, 'lfs-c', 'free text', 'lfs-s2', 'draft', 50) returning id into fid;
  reset role;
  alter table public.grade_audit_logs add constraint lfs_break check (new_grade is distinct from 99) not valid;
  set local role authenticated;
  begin
    update public.ai_feedback set score = 99 where id = fid;
    raise exception 'FAIL 4: the grade was saved without a log row';
  exception when check_violation then null;
  end;
  reset role;
  if (select score from public.ai_feedback where id = fid) <> 50 then
    raise exception 'FAIL 4: the grade changed without a log row';
  end if;

  -- 5: a change without a signed-in user is refused, there is nobody to log
  perform set_config('request.jwt.claims', '', true), set_config('request.jwt.claim.sub', '', true);
  begin
    update public.ai_feedback set score = 60 where id = fid;
    raise exception 'FAIL 5: a change without a user was saved';
  exception when not_null_violation then null;
  end;

  raise notice 'team1 log feedback saves test: PASSED';
end $$;

rollback;
