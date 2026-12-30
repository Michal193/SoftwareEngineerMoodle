-- AB#274 (US 68): points per question, publishing the results, and a student's own quiz grade.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON 202612300005_team1_quiz_taking.sql.
--
-- The grade is calculated here, because students cannot read which option is correct.
-- backend-courses recognizes the messages of "raise exception" below: change them together.
begin;

alter table public.quiz_questions
  add column if not exists points numeric(6, 2) not null default 1 check (points > 0);

alter table public.quizzes
  add column if not exists results_published boolean not null default false,
  add column if not exists results_published_at timestamptz;

drop policy if exists "quizzes start without results" on public.quizzes;
create policy "quizzes start without results" on public.quizzes
  as restrictive for insert to authenticated
  with check (not results_published and results_published_at is null);

-- Only the course staff, and only after the quiz closed: until then other students still answer.
create or replace function public.publish_quiz_results(p_course_id text, p_quiz_id text)
returns public.quizzes language plpgsql security definer set search_path = '' as $$
declare
  quiz public.quizzes;
begin
  if not public.is_course_staff(p_course_id) then
    raise exception 'Only course staff can publish results' using errcode = '42501';
  end if;
  select * into quiz from public.quizzes where id = p_quiz_id and course_id = p_course_id for update;
  if not found then
    raise exception 'Quiz not found';
  end if;
  if not quiz.is_published or now() < quiz.closes_at then
    raise exception 'Quiz has not closed yet';
  end if;
  -- Publishing again changes nothing; the first publishing time is kept.
  update public.quizzes
    set results_published = true, results_published_at = coalesce(results_published_at, now())
    where id = quiz.id
    returning * into quiz;
  return quiz;
end;
$$;

-- The grade of the signed-in student only: there is no parameter for another student.
create or replace function public.get_my_quiz_grade(p_course_id text, p_quiz_id text)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare
  quiz public.quizzes;
  mine public.quiz_submissions;
begin
  -- list_published_quizzes() returns nothing to someone who is not an active member of the course.
  select q.* into quiz
    from public.quizzes q join public.list_published_quizzes(p_course_id) visible on visible.id = q.id
    where q.id = p_quiz_id;
  if not found then
    raise exception 'Quiz not found';
  end if;
  select * into mine from public.quiz_submissions
    where quiz_id = quiz.id and student_id = auth.uid() and status = 'submitted';
  if not found then
    raise exception 'No submitted quiz';
  end if;
  if not quiz.results_published then
    return jsonb_build_object('results_published', false);
  end if;
  return (
    select jsonb_build_object(
      'results_published', true, 'submitted_at', mine.submitted_at,
      -- A question without an answer, or with a wrong one, gives 0 points.
      'score', coalesce(sum(q.points) filter (where o.is_correct), 0),
      'max_score', coalesce(sum(q.points), 0)
    )
    from public.quiz_questions q
    left join public.quiz_answers a on a.question_id = q.id and a.submission_id = mine.id
    left join public.quiz_options o on o.id = a.option_id and o.question_id = q.id
    where q.quiz_id = quiz.id
  );
end;
$$;

revoke all on function public.publish_quiz_results(text, text) from public, anon;
revoke all on function public.get_my_quiz_grade(text, text) from public, anon;
grant execute on function public.publish_quiz_results(text, text) to authenticated;
grant execute on function public.get_my_quiz_grade(text, text) to authenticated;

commit;
