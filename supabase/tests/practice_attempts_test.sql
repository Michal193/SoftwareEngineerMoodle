-- Run on a disposable database after applying the practice attempts migration.
begin;

insert into auth.users (id, email, raw_user_meta_data) values
  ('c1360000-0000-4000-8000-000000000001', 'practice-owner@example.test',
   '{"first_name":"Test","last_name":"Owner","national_id":"136000001"}'),
  ('c1360000-0000-4000-8000-000000000002', 'practice-outsider@example.test',
   '{"first_name":"Test","last_name":"Outsider","national_id":"136000002"}');
insert into public.course_catalog (id, title) values ('practice-136-course', 'Practice test course');
insert into public.course_memberships (course_id, user_id, role)
values ('practice-136-course', 'c1360000-0000-4000-8000-000000000001', 'student');

do $$
declare
  v_owner constant uuid := 'c1360000-0000-4000-8000-000000000001';
  v_other constant uuid := 'c1360000-0000-4000-8000-000000000002';
  v_course constant text := 'practice-136-course';
  v_submit constant text := 'public.submit_practice_attempt(uuid,uuid,jsonb)';
  v_create constant text := 'public.create_practice_attempt(uuid,text,text,text,text,jsonb)';
  v_questions jsonb;
  v_exam_questions jsonb;
  v_attempt uuid;
  v_demo uuid;
  v_exam_attempt uuid;
  v_result jsonb;
  v_exam_result jsonb;
  v_duplicate jsonb;
  v_grades_before bigint;
  v_grades_after bigint;
begin
  if has_function_privilege('anon', v_submit, 'EXECUTE')
      or has_function_privilege('authenticated', v_submit, 'EXECUTE')
      or has_function_privilege('authenticated', v_create, 'EXECUTE')
      or has_table_privilege('anon', 'public.practice_attempt_questions', 'SELECT')
      or has_table_privilege('authenticated', 'public.practice_attempt_questions', 'SELECT')
      or has_table_privilege('authenticated', 'public.practice_attempts', 'SELECT') then
    raise exception 'A browser role can access private practice data or RPCs';
  end if;

  if to_regclass('public.grades') is not null then
    execute 'select count(*) from public.grades' into v_grades_before;
  end if;

  select jsonb_agg(jsonb_build_object(
    'question', 'Question ' || i, 'options', jsonb_build_array('A', 'B', 'C', 'D'),
    'correct_option', 1, 'explanation', case when i = 0 then null else 'Explanation ' || i end
  ) order by i)
  into v_questions from generate_series(0, 4) i;

  select jsonb_agg(jsonb_build_object(
    'question', 'Exam Question ' || i, 'options', jsonb_build_array('A', 'B', 'C', 'D'),
    'correct_option', 2, 'explanation', 'Exam explanation ' || i
  ) order by i)
  into v_exam_questions from generate_series(0, 9) i;

  set local role service_role;
  v_attempt := public.create_practice_attempt(v_owner, v_course, 'topic-136', 'practice', 'course', v_questions);
  v_demo := public.create_practice_attempt(v_other, 'demo-course', 'topic', 'practice', 'demo', v_questions);
  begin
    perform public.create_practice_attempt(v_other, v_course, 'topic-136', 'practice', 'course', v_questions);
    raise exception 'A student outside the course could create an attempt';
  exception when sqlstate 'PT403' then null;
  end;
  begin
    perform public.submit_practice_attempt(v_attempt, v_other, '[1,1,1,1,1]');
    raise exception 'A different student could submit the attempt';
  exception when sqlstate 'PT404' then null;
  end;
  begin
    perform public.submit_practice_attempt(v_attempt, v_owner, '[1]');
    raise exception 'A submission with the wrong answer count succeeded';
  exception when sqlstate 'PT422' then null;
  end;
  begin
    perform public.submit_practice_attempt(v_attempt, v_owner, '[1,1,1,1,4]');
    raise exception 'An out-of-range answer succeeded';
  exception when sqlstate 'PT422' then null;
  end;

  v_result := public.submit_practice_attempt(v_attempt, v_owner, '[null,0,1,1,1]');
  v_duplicate := public.submit_practice_attempt(v_attempt, v_owner, '[1,1,1,1,1]');
  if v_result is distinct from v_duplicate or v_result ->> 'correct' is distinct from '3'
      or v_result ->> 'percentage' is distinct from '60'
      or v_result #>> '{wrongAnswers,0,studentAnswer}' is distinct from ''
      or v_result #>> '{wrongAnswers,1,correctAnswer}' is distinct from 'B'
      or v_result #>> '{wrongAnswers,1,explanation}' is distinct from 'Explanation 1' then
    raise exception 'Incorrect or non-idempotent grading: %', v_result;
  end if;

  -- AB#236: Exam simulation (10 questions) score and percentage calculations.
  v_exam_attempt := public.create_practice_attempt(v_owner, v_course, null, 'exam', 'course', v_exam_questions);
  v_exam_result := public.submit_practice_attempt(v_exam_attempt, v_owner, '[2,2,2,2,2,2,2,0,1,null]');
  if v_exam_result ->> 'correct' is distinct from '7'
      or v_exam_result ->> 'total' is distinct from '10'
      or v_exam_result ->> 'percentage' is distinct from '70'
      or jsonb_array_length(v_exam_result -> 'wrongAnswers') <> 3 then
    raise exception 'Incorrect 70 percent exam simulation grading: %', v_exam_result;
  end if;

  v_exam_attempt := public.create_practice_attempt(v_owner, v_course, null, 'exam', 'course', v_exam_questions);
  v_exam_result := public.submit_practice_attempt(v_exam_attempt, v_owner, '[2,2,2,2,2,2,2,2,2,2]');
  if v_exam_result ->> 'correct' is distinct from '10'
      or v_exam_result ->> 'total' is distinct from '10'
      or v_exam_result ->> 'percentage' is distinct from '100'
      or jsonb_array_length(v_exam_result -> 'wrongAnswers') <> 0 then
    raise exception 'Incorrect 100 percent exam simulation grading: %', v_exam_result;
  end if;

  v_exam_attempt := public.create_practice_attempt(v_owner, v_course, null, 'exam', 'course', v_exam_questions);
  v_exam_result := public.submit_practice_attempt(v_exam_attempt, v_owner, '[0,0,0,0,0,0,0,0,0,null]');
  if v_exam_result ->> 'correct' is distinct from '0'
      or v_exam_result ->> 'total' is distinct from '10'
      or v_exam_result ->> 'percentage' is distinct from '0'
      or jsonb_array_length(v_exam_result -> 'wrongAnswers') <> 10 then
    raise exception 'Incorrect 0 percent exam simulation grading: %', v_exam_result;
  end if;

  reset role;
  if not exists (
    select 1 from public.practice_attempts
    where id = v_attempt and user_id = v_owner and course_id = v_course
      and topic_id = 'topic-136' and submitted_at is not null
      and answers = '[null,0,1,1,1]'::jsonb and result = v_result
  ) or (select count(*) from public.practice_attempt_questions where attempt_id = v_attempt) <> 5 then
    raise exception 'The attempt, course association, answers or question set was not stored';
  end if;

  if to_regclass('public.grades') is not null then
    execute 'select count(*) from public.grades' into v_grades_after;
    if v_grades_after is distinct from v_grades_before then
      raise exception 'Practice or exam simulation modified official course grades';
    end if;
  end if;

  delete from public.course_memberships where user_id = v_owner and course_id = v_course;
  update public.practice_attempts set expires_at = now() - interval '1 second' where id = v_demo;
  set local role service_role;
  begin
    perform public.submit_practice_attempt(v_attempt, v_owner, '[1,1,1,1,1]');
    raise exception 'An unenrolled student could retrieve the result';
  exception when sqlstate 'PT404' then null;
  end;
  begin
    perform public.submit_practice_attempt(v_demo, v_other, '[1,1,1,1,1]');
    raise exception 'An expired attempt could be submitted';
  exception when sqlstate 'PT404' then null;
  end;
  reset role;
end;
$$;

rollback;