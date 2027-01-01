-- Test of 202612300005_team1_quiz_taking.sql. Run it after the migration, in the SQL Editor or psql.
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

  -- Who may open the quiz
  set local role authenticated;
  perform pg_temp.login(other);
  perform pg_temp.expect('not enrolled', pg_temp.try($q$select public.take_quiz('quiz-test-a', 'qt-1')$q$), 'Student is not enrolled in this course');
  perform pg_temp.login(staff);
  perform pg_temp.expect('staff takes', pg_temp.try($q$select public.take_quiz('quiz-test-a', 'qt-1')$q$), 'Student is not enrolled in this course');
  perform pg_temp.login(student);
  perform pg_temp.expect('draft quiz', pg_temp.try($q$select public.take_quiz('quiz-test-a', 'qt-draft')$q$), 'Quiz is not published');

  -- The questions come without the correct answers
  result := public.take_quiz('quiz-test-a', 'qt-1');
  perform pg_temp.expect('questions', jsonb_array_length(result -> 'questions')::text, '3');
  perform pg_temp.expect('status', result ->> 'status', 'in_progress');
  if result::text like '%is_correct%' then raise exception 'FAIL: the correct answer is exposed'; end if;

  -- Saving and changing a draft
  perform public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": "q1n", "q2": "q2n"}');
  perform public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": "q1y"}');
  perform public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": "q1y"}');
  perform pg_temp.expect('draft', (public.take_quiz('quiz-test-a', 'qt-1') -> 'answers')::text, '{"q1": "q1y", "q2": "q2n"}');
  perform pg_temp.expect('one submission', (select count(*)::text from public.quiz_submissions), '1');
  perform pg_temp.expect('option of another question', pg_temp.try($q$select public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": "q2y"}')$q$), 'Answer does not belong to this quiz');
  perform pg_temp.expect('question of another quiz', pg_temp.try($q$select public.save_quiz_answers('quiz-test-a', 'qt-1', '{"qx": "qxy"}')$q$), 'Answer does not belong to this quiz');
  perform pg_temp.expect('empty answer', pg_temp.try($q$select public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": null}')$q$), 'Answer does not belong to this quiz');

  -- No way around the functions
  perform pg_temp.expect('direct update', pg_temp.try('update public.quiz_submissions set status = ''submitted'''), 'permission denied for table quiz_submissions');
  perform pg_temp.expect('direct insert', pg_temp.try('insert into public.quiz_answers (submission_id, question_id, option_id) values (''a'', ''q1'', ''q1y'')'), 'permission denied for table quiz_answers');
  perform pg_temp.expect('internal function', pg_temp.try($q$select public.open_quiz_draft('quiz-test-a', 'qt-1')$q$), 'permission denied for function open_quiz_draft');
  perform pg_temp.login(other);
  perform pg_temp.expect('other reads submissions', (select count(*)::text from public.quiz_submissions), '0');
  perform pg_temp.expect('other reads answers', (select count(*)::text from public.quiz_answers), '0');

  -- Submitting saves the last answers and locks the quiz
  perform pg_temp.login(student);
  result := public.submit_quiz('quiz-test-a', 'qt-1', '{"q2": "q2y"}');
  perform pg_temp.expect('receipt', (result ->> 'answered_count') || ' of ' || (result ->> 'question_count'), '2 of 3');
  perform pg_temp.expect('save after submit', pg_temp.try($q$select public.save_quiz_answers('quiz-test-a', 'qt-1', '{"q1": "q1n"}')$q$), 'Quiz was already submitted');
  perform pg_temp.expect('submit twice', pg_temp.try($q$select public.submit_quiz('quiz-test-a', 'qt-1', '{}')$q$), 'Quiz was already submitted');

  -- Outside the window: a draft is closed, a submitted quiz can still be read
  perform public.save_quiz_answers('quiz-test-a', 'qt-2', '{"qx": "qxy"}');
  reset role;
  perform pg_temp.expect('lock in the table', pg_temp.try('update public.quiz_answers set option_id = ''q1n'' where question_id = ''q1'''), 'Quiz was already submitted');
  perform pg_temp.expect('lock on delete', pg_temp.try('delete from public.quiz_answers where question_id = ''q1'''), 'Quiz was already submitted');
  perform pg_temp.expect('reopen', pg_temp.try('update public.quiz_submissions set status = ''in_progress'', submitted_at = null where quiz_id = ''qt-1'''), 'Quiz was already submitted');
  update public.quizzes set closes_at = now() where id in ('qt-1', 'qt-2');
  set local role authenticated;
  perform pg_temp.login(student);
  perform pg_temp.expect('save after closing', pg_temp.try($q$select public.save_quiz_answers('quiz-test-a', 'qt-2', '{"qx": "qxn"}')$q$), 'Quiz is not open now');
  perform pg_temp.expect('submit after closing', pg_temp.try($q$select public.submit_quiz('quiz-test-a', 'qt-2', '{}')$q$), 'Quiz is not open now');
  perform pg_temp.expect('read after submit', (public.take_quiz('quiz-test-a', 'qt-1') -> 'answers')::text, '{"q1": "q1y", "q2": "q2y"}');

  set local role anon;
  if pg_temp.try($q$select public.take_quiz('quiz-test-a', 'qt-1')$q$) = 'ok' then raise exception 'FAIL: anon takes a quiz'; end if;
  reset role;
  raise notice 'team1 quiz taking test: PASSED';
end $$;

rollback;
