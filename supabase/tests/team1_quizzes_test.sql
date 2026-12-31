-- Test of 202612300003_team1_quizzes.sql. Run it after the migration.
-- Everything is rolled back. Needs at least four rows in public.profiles.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config(
    'request.jwt.claims',
    json_build_object('sub', p_user, 'role', 'authenticated')::text,
    true
  ), set_config('request.jwt.claim.sub', p_user::text, true);
$$;

do $$
declare
  staff uuid;
  student uuid;
  other_staff uuid;
  blocked_staff uuid;
  created_quiz jsonb;
  created_quiz_id text;
  n integer;
begin
  select id into staff from public.profiles order by id limit 1;
  select id into student from public.profiles where id <> staff order by id limit 1;
  select id into other_staff from public.profiles where id not in (staff, student) order by id limit 1;
  select id into blocked_staff from public.profiles
    where id not in (staff, student, other_staff) order by id limit 1;
  if blocked_staff is null then
    raise exception 'TEST SETUP: public.profiles needs at least 4 users';
  end if;

  update public.profiles set role = 'lecturer', status = 'active' where id in (staff, other_staff);
  update public.profiles set role = 'student', status = 'active' where id = student;
  update public.profiles set role = 'lecturer', status = 'blocked' where id = blocked_staff;
  insert into public.course_catalog (id, title)
    values ('quiz-test-a', 'A'), ('quiz-test-b', 'B');
  insert into public.course_memberships (course_id, user_id, role) values
    ('quiz-test-a', staff, 'lecturer'),
    ('quiz-test-a', student, 'student'),
    ('quiz-test-b', other_staff, 'lecturer'),
    ('quiz-test-a', blocked_staff, 'lecturer');

  -- The active lecturer creates all rows through one authenticated RPC transaction.
  perform pg_temp.login(staff);
  set local role authenticated;
  created_quiz := public.create_course_quiz(
    'quiz-test-a',
    'Network basics',
    '[{"question_text":"Which protocol resolves names?","options":[
      {"option_text":"DNS","is_correct":true},
      {"option_text":"SSH","is_correct":false}
    ]}]'::jsonb
  );
  created_quiz_id := created_quiz ->> 'id';
  if created_quiz_id is null or created_quiz ->> 'created_by' <> staff::text then
    raise exception 'FAIL: staff could not create a quiz attributed to herself';
  end if;
  if created_quiz #>> '{questions,0,options,0,is_correct}' <> 'true' then
    raise exception 'FAIL: RPC did not return the correct-answer flag to staff';
  end if;
  select count(*) into n
    from public.quiz_options op
    join public.quiz_questions qn on qn.id = op.question_id
    where qn.quiz_id = created_quiz_id;
  if n <> 2 then raise exception 'FAIL: quiz option rows were not saved'; end if;

  -- Direct table writes remain unavailable even to staff.
  begin
    insert into public.quizzes (id, course_id, title, created_by)
      values ('quiz-direct-write', 'quiz-test-a', 'Direct', staff::text);
    raise exception 'FAIL: authenticated staff wrote directly to quizzes';
  exception when insufficient_privilege then null;
  end;

  -- The database also rejects malformed RPC input, independent of API validation.
  begin
    perform public.create_course_quiz(
      'quiz-test-a',
      'Invalid',
      '[{"question_text":"Q","options":[
        {"option_text":"A","is_correct":false},
        {"option_text":"B","is_correct":false}
      ]}]'::jsonb
    );
    raise exception 'FAIL: RPC accepted a question without exactly one correct option';
  exception when invalid_parameter_value then null;
  end;
  reset role;

  -- A course student cannot read even the is_correct-bearing option rows.
  perform pg_temp.login(student);
  set local role authenticated;
  select count(*) into n from public.quizzes where id = created_quiz_id;
  if n <> 0 then raise exception 'FAIL: a student read a staff-only quiz'; end if;
  select count(*) into n from public.quiz_options;
  if n <> 0 then raise exception 'FAIL: a student read quiz options'; end if;
  begin
    perform public.create_course_quiz(
      'quiz-test-a', 'Student quiz', '[]'::jsonb
    );
    raise exception 'FAIL: a student created a quiz';
  exception when insufficient_privilege then null;
  end;
  reset role;

  -- Course B staff and blocked staff also see no quiz rows.
  perform pg_temp.login(other_staff);
  set local role authenticated;
  select count(*) into n from public.quizzes where id = created_quiz_id;
  if n <> 0 then raise exception 'FAIL: another course read the quiz'; end if;
  reset role;

  perform pg_temp.login(blocked_staff);
  set local role authenticated;
  select count(*) into n from public.quizzes where id = created_quiz_id;
  if n <> 0 then raise exception 'FAIL: blocked staff read the quiz'; end if;
  reset role;

  -- Anonymous callers receive no table privilege.
  set local role anon;
  begin
    perform 1 from public.quiz_options;
    raise exception 'FAIL: anon read quiz options';
  exception when insufficient_privilege then null;
  end;
  reset role;

  raise notice 'team1 quizzes access test: PASSED';
end;
$$;

rollback;
