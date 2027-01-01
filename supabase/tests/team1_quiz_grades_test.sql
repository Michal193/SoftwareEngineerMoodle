-- Test of 202612300006_team1_quiz_grades.sql. Run it after the migration, in the SQL Editor or psql.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 3 rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

-- Runs a statement and returns the error message, or 'ok'.
create function pg_temp.try(p_sql text) returns text language plpgsql as $$
begin
  execute p_sql;
  return 'ok';
exception when others then return sqlerrm;
end $$;

create function pg_temp.expect(p_what text, p_actual text, p_expected text) returns void language plpgsql as $$
begin
  if p_actual is distinct from p_expected then
    raise exception 'FAIL: % - got "%", expected "%"', p_what, p_actual, p_expected;
  end if;
end $$;

do $$
declare
  staff uuid; student uuid; other uuid; result jsonb;
begin
  select id into staff from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff order by id limit 1;
  select id into other from public.profiles where id not in (staff, student) order by id limit 1;
  if other is null then raise exception 'TEST SETUP: public.profiles needs at least 3 users'; end if;
  update public.profiles set role = 'lecturer', status = 'active' where id = staff;
  update public.profiles set role = 'student', status = 'active' where id in (student, other);
  insert into public.course_catalog (id, title) values ('quiz-test-a', 'A'), ('quiz-test-b', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('quiz-test-a', staff, 'lecturer'), ('quiz-test-a', student, 'student'), ('quiz-test-b', other, 'student');

  insert into public.quizzes (id, course_id, title, created_by) values
    ('qt-1', 'quiz-test-a', 'One', staff), ('qt-2', 'quiz-test-a', 'Two', staff), ('qt-draft', 'quiz-test-a', 'Draft', staff);
  insert into public.quiz_questions (id, quiz_id, position, question_text) values
    ('q1', 'qt-1', 1, 'A?'), ('q2', 'qt-1', 2, 'B?'), ('q3', 'qt-1', 3, 'C?'), ('qx', 'qt-2', 1, 'X?');
  insert into public.quiz_options (id, question_id, position, option_text, is_correct) values
    ('q1y', 'q1', 1, 'yes', true), ('q1n', 'q1', 2, 'no', false),
    ('q2y', 'q2', 1, 'yes', true), ('q2n', 'q2', 2, 'no', false),
    ('q3y', 'q3', 1, 'yes', true), ('q3n', 'q3', 2, 'no', false),
    ('qxy', 'qx', 1, 'yes', true), ('qxn', 'qx', 2, 'no', false);
  update public.quizzes set is_published = true, published_at = now(),
    opens_at = now() - interval '1 hour', closes_at = now() + interval '1 hour' where id in ('qt-1', 'qt-2');

  perform pg_temp.expect('default points', (select points::int::text from public.quiz_questions where id = 'q1'), '1');
  update public.quiz_questions set points = 2.5 where id = 'q1';
  update public.quiz_questions set points = 4 where id = 'q2';

  -- q1 is right (2.5), q2 is wrong (4) and q3 has no answer (1)
  set local role authenticated;
  perform pg_temp.login(student);
  perform pg_temp.expect('before submitting', pg_temp.try($q$select public.get_my_quiz_grade('quiz-test-a', 'qt-1')$q$), 'No submitted quiz');
  perform public.submit_quiz('quiz-test-a', 'qt-1', '{"q1": "q1y", "q2": "q2n"}');
  perform pg_temp.expect('before publishing', public.get_my_quiz_grade('quiz-test-a', 'qt-1')::text, '{"results_published": false}');

  -- Only the course staff publishes results, and only after the quiz closed
  perform pg_temp.expect('student publishes', pg_temp.try($q$select public.publish_quiz_results('quiz-test-a', 'qt-1')$q$), 'Only course staff can publish results');
  perform pg_temp.login(staff);
  perform pg_temp.expect('still open', pg_temp.try($q$select public.publish_quiz_results('quiz-test-a', 'qt-1')$q$), 'Quiz has not closed yet');
  perform pg_temp.expect('never published', pg_temp.try($q$select public.publish_quiz_results('quiz-test-a', 'qt-draft')$q$), 'Quiz has not closed yet');
  perform pg_temp.expect('wrong course', pg_temp.try($q$select public.publish_quiz_results('quiz-test-b', 'qt-1')$q$), 'Only course staff can publish results');
  reset role;
  update public.quizzes set closes_at = now() where id = 'qt-1';
  set local role authenticated;
  perform pg_temp.login(staff);
  perform pg_temp.expect('publish', pg_temp.try($q$select public.publish_quiz_results('quiz-test-a', 'qt-1')$q$), 'ok');
  perform pg_temp.expect('publish again', pg_temp.try($q$select public.publish_quiz_results('quiz-test-a', 'qt-1')$q$), 'ok');

  -- The student sees her own exact grade
  perform pg_temp.login(student);
  result := public.get_my_quiz_grade('quiz-test-a', 'qt-1');
  perform pg_temp.expect('score', (result ->> 'score')::numeric::float::text, '2.5');
  perform pg_temp.expect('max score', (result ->> 'max_score')::numeric::float::text, '7.5');
  if result::text like '%is_correct%' then raise exception 'FAIL: the correct answer is exposed'; end if;

  -- Another student of the course gets no grade, and a stranger does not see the quiz
  perform pg_temp.login(other);
  perform pg_temp.expect('stranger', pg_temp.try($q$select public.get_my_quiz_grade('quiz-test-a', 'qt-1')$q$), 'Quiz not found');
  reset role;
  insert into public.course_memberships (course_id, user_id, role) values ('quiz-test-a', other, 'student');
  set local role authenticated;
  perform pg_temp.login(other);
  perform pg_temp.expect('classmate', pg_temp.try($q$select public.get_my_quiz_grade('quiz-test-a', 'qt-1')$q$), 'No submitted quiz');

  set local role anon;
  if pg_temp.try($q$select public.get_my_quiz_grade('quiz-test-a', 'qt-1')$q$) = 'ok' then raise exception 'FAIL: anon reads a grade'; end if;
  reset role;
  raise notice 'team1 quiz grades test: PASSED';
end $$;

rollback;
