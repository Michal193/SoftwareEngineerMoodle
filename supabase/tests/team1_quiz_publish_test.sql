-- Test of 202612300004_team1_quiz_publish.sql. Run it after the migration, in the SQL Editor or psql.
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

create function pg_temp.publish(p_quiz text, p_opens text, p_closes text) returns text language sql as $$
  select pg_temp.try(format('select public.publish_quiz(%L, %L, now() + %L::interval, now() + %L::interval)',
                            'quiz-test-a', p_quiz, p_opens, p_closes));
$$;

create function pg_temp.expect(p_what text, p_actual text, p_expected text) returns void language plpgsql as $$
begin
  if p_actual is distinct from p_expected then
    raise exception 'FAIL: % - got "%", expected "%"', p_what, p_actual, p_expected;
  end if;
end $$;

do $$
declare
  staff uuid; student uuid; outsider uuid; first_time timestamptz; bad text;
begin
  select id into staff from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff order by id limit 1;
  select id into outsider from public.profiles where id not in (staff, student) order by id limit 1;
  if outsider is null then raise exception 'TEST SETUP: public.profiles needs at least 3 users'; end if;
  update public.profiles set role = 'lecturer', status = 'active' where id in (staff, outsider);
  update public.profiles set role = 'student', status = 'active' where id = student;
  insert into public.course_catalog (id, title) values ('quiz-test-a', 'A'), ('quiz-test-b', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('quiz-test-a', staff, 'lecturer'), ('quiz-test-a', student, 'student'), ('quiz-test-b', outsider, 'lecturer');

  insert into public.quizzes (id, course_id, title, created_by)
    select 'qt-' || name, 'quiz-test-a', name, staff
    from unnest(array['good', 'empty', 'one-option', 'no-correct', 'two-correct']) name;
  insert into public.quiz_questions (id, quiz_id, position, question_text)
    select 'qt-q-' || name, 'qt-' || name, 1, 'Question'
    from unnest(array['good', 'one-option', 'no-correct', 'two-correct']) name;
  insert into public.quiz_options (id, question_id, position, option_text, is_correct) values
    ('qt-1', 'qt-q-good', 1, 'yes', true), ('qt-2', 'qt-q-good', 2, 'no', false),
    ('qt-3', 'qt-q-one-option', 1, 'yes', true),
    ('qt-4', 'qt-q-no-correct', 1, 'yes', false), ('qt-5', 'qt-q-no-correct', 2, 'no', false);
  -- A stricter table (AB#267) may already refuse a second correct answer.
  begin
    insert into public.quiz_options (id, question_id, position, option_text, is_correct) values
      ('qt-6', 'qt-q-two-correct', 1, 'yes', true), ('qt-7', 'qt-q-two-correct', 2, 'no', true);
  exception when others then null;
  end;

  -- Nobody but the course staff publishes
  set local role authenticated;
  perform pg_temp.login(student);
  perform pg_temp.expect('student publishes', pg_temp.publish('qt-good', '-1 hour', '1 hour'), 'Only course staff can publish a quiz');
  perform pg_temp.login(outsider);
  perform pg_temp.expect('other lecturer publishes', pg_temp.publish('qt-good', '-1 hour', '1 hour'), 'Only course staff can publish a quiz');
  perform pg_temp.expect('other course sees no quiz', (select count(*)::text from public.list_published_quizzes('quiz-test-a')), '0');

  -- A draft is hidden from students
  perform pg_temp.login(student);
  perform pg_temp.expect('drafts in the list', (select count(*)::text from public.list_published_quizzes('quiz-test-a')), '0');
  perform pg_temp.expect('start a draft', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'Quiz is not published');

  -- Dates and questions are checked
  perform pg_temp.login(staff);
  perform pg_temp.expect('closes when it opens', pg_temp.publish('qt-good', '1 hour', '1 hour'), 'Quiz must close after it opens');
  perform pg_temp.expect('missing date', pg_temp.publish('qt-good', null, '1 hour'), 'Quiz must close after it opens');
  perform pg_temp.expect('already over', pg_temp.publish('qt-good', '-2 hours', '-1 hour'), 'Quiz closing time has passed');
  perform pg_temp.expect('unknown quiz', pg_temp.publish('qt-none', '-1 hour', '1 hour'), 'Quiz not found');
  foreach bad in array array['empty', 'one-option', 'no-correct', 'two-correct'] loop
    perform pg_temp.expect(bad, pg_temp.publish('qt-' || bad, '-1 hour', '1 hour'), 'Quiz has no valid questions');
  end loop;
  perform pg_temp.expect('publish', pg_temp.publish('qt-good', '1 hour', '2 hours'), 'ok');

  -- No way around the function
  if pg_temp.try($q$update public.quizzes set is_published = true where id = 'qt-empty'$q$) = 'ok' then
    raise exception 'FAIL: staff can publish with a direct update';
  end if;
  if pg_temp.try(format('insert into public.quizzes (id, course_id, title, created_by, is_published, opens_at, closes_at, published_at) values (%L, %L, %L, %L, true, now(), now() + interval %L, now())',
       'qt-x', 'quiz-test-a', 'x', staff, '1 hour')) = 'ok' then
    raise exception 'FAIL: staff can create a published quiz';
  end if;

  -- Before, during and after the window
  perform pg_temp.login(student);
  perform pg_temp.expect('status before', (select status from public.list_published_quizzes('quiz-test-a')), 'upcoming');
  perform pg_temp.expect('start before', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'Quiz is not open now');
  if (select count(*) from public.quiz_options) <> 0 then
    raise exception 'FAIL: a student reads the correct answers';
  end if;

  reset role;
  select published_at - interval '1 day' into first_time from public.quizzes where id = 'qt-good';
  update public.quizzes set published_at = first_time where id = 'qt-good';
  set local role authenticated;
  perform pg_temp.login(staff);
  perform pg_temp.expect('publish again', pg_temp.publish('qt-good', '-1 hour', '1 hour'), 'ok');
  perform pg_temp.login(student);
  perform pg_temp.expect('status during', (select status from public.list_published_quizzes('quiz-test-a')), 'open');
  perform pg_temp.expect('start during', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'ok');

  reset role;
  perform pg_temp.expect('first publishing time', (select published_at::text from public.quizzes where id = 'qt-good'), first_time::text);
  update public.quizzes set closes_at = now() where id = 'qt-good'; -- the closing moment itself is outside
  set local role authenticated;
  perform pg_temp.login(student);
  perform pg_temp.expect('status after', (select status from public.list_published_quizzes('quiz-test-a')), 'closed');
  perform pg_temp.expect('start after', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'Quiz is not open now');

  -- Only enrolled, active students start a quiz
  perform pg_temp.login(outsider);
  perform pg_temp.expect('outsider starts', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'Student is not enrolled in this course');
  reset role;
  update public.profiles set status = 'blocked' where id = student;
  set local role authenticated;
  perform pg_temp.login(student);
  perform pg_temp.expect('blocked student starts', pg_temp.try($q$select public.require_open_quiz('quiz-test-a', 'qt-good')$q$), 'Student is not enrolled in this course');
  perform pg_temp.expect('blocked student lists', (select count(*)::text from public.list_published_quizzes('quiz-test-a')), '0');

  set local role anon;
  if pg_temp.try($q$select * from public.list_published_quizzes('quiz-test-a')$q$) = 'ok' then
    raise exception 'FAIL: anon can list quizzes';
  end if;
  reset role;
  raise notice 'team1 quiz publish test: PASSED';
end $$;

rollback;
