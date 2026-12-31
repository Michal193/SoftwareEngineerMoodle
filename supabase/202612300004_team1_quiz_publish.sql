-- AB#270 (US 66): publish a quiz with an availability window.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON the quiz tables of AB#267 (quizzes, quiz_questions, quiz_options),
-- 202612140002_course_memberships.sql and 202612160002_ai_feedback.sql (is_course_staff).
--
-- Access model (backend-courses uses the anon key + the user's own token, no service_role key):
--   * Only publish_quiz() publishes a quiz: it checks the staff member, the dates and the questions.
--   * Course members get the published quizzes only through list_published_quizzes(), which returns
--     no questions and no correct answers.
--   * require_open_quiz() is shared with quiz-taking (AB#272). The database clock decides.
-- backend-courses recognizes the messages of "raise exception" below: change them together.
begin;

alter table public.quizzes
  add column if not exists opens_at timestamptz,
  add column if not exists closes_at timestamptz,
  add column if not exists published_at timestamptz,
  add column if not exists is_published boolean not null default false;

alter table public.quizzes drop constraint if exists quizzes_published_window_check;
alter table public.quizzes add constraint quizzes_published_window_check check (
  not is_published
  or (opens_at is not null and closes_at is not null and published_at is not null and opens_at < closes_at)
);

-- Users can neither change a quiz directly nor create one that is already published.
revoke update on public.quizzes from public, anon, authenticated;
drop policy if exists "quizzes start as drafts" on public.quizzes;
create policy "quizzes start as drafts" on public.quizzes
  as restrictive for insert to authenticated
  with check (not is_published and opens_at is null and closes_at is null and published_at is null);

create or replace function public.publish_quiz(
  p_course_id text, p_quiz_id text, p_opens_at timestamptz, p_closes_at timestamptz
)
returns public.quizzes language plpgsql security definer set search_path = '' as $$
declare
  quiz public.quizzes;
begin
  if not public.is_course_staff(p_course_id) then
    raise exception 'Only course staff can publish a quiz' using errcode = '42501';
  end if;
  select * into quiz from public.quizzes where id = p_quiz_id and course_id = p_course_id for update;
  if not found then
    raise exception 'Quiz not found';
  end if;
  if p_opens_at is null or p_closes_at is null or p_closes_at <= p_opens_at then
    raise exception 'Quiz must close after it opens';
  end if;
  if p_closes_at <= now() then
    raise exception 'Quiz closing time has passed';
  end if;
  if not exists (select 1 from public.quiz_questions where quiz_id = quiz.id)
    or exists (
      select 1
      from public.quiz_questions q
      left join public.quiz_options o on o.question_id = q.id
      where q.quiz_id = quiz.id
      group by q.id, q.question_text
      having coalesce(btrim(q.question_text), '') = ''
        or count(o.id) < 2
        or count(o.id) filter (where o.is_correct) <> 1
        or count(o.id) filter (where coalesce(btrim(o.option_text), '') = '') > 0
    )
  then
    raise exception 'Quiz has no valid questions';
  end if;

  -- Publishing again only changes the window; the first publishing time is kept.
  update public.quizzes
    set is_published = true, opens_at = p_opens_at, closes_at = p_closes_at,
        published_at = coalesce(published_at, now())
    where id = quiz.id
    returning * into quiz;
  return quiz;
end;
$$;

-- security definer: students cannot read the quiz tables themselves.
create or replace function public.list_published_quizzes(p_course_id text)
returns table (id text, course_id text, title text, opens_at timestamptz, closes_at timestamptz, status text)
language sql stable security definer set search_path = '' as $$
  select q.id, q.course_id, q.title, q.opens_at, q.closes_at,
    case when now() < q.opens_at then 'upcoming' when now() < q.closes_at then 'open' else 'closed' end
  from public.quizzes q
  where q.course_id = p_course_id and q.is_published
    and exists (
      select 1
      from public.course_memberships m join public.profiles p on p.id = m.user_id
      where m.course_id = p_course_id and m.user_id = (select auth.uid()) and p.status = 'active'
    )
  order by q.opens_at, q.title;
$$;

-- Used before a student sees or answers a quiz. Returns it only while it is published and open.
create or replace function public.require_open_quiz(p_course_id text, p_quiz_id text)
returns public.quizzes language plpgsql stable security definer set search_path = '' as $$
declare
  quiz public.quizzes;
begin
  if not exists (
    select 1
    from public.course_memberships m join public.profiles p on p.id = m.user_id
    where m.course_id = p_course_id and m.user_id = (select auth.uid())
      and m.role = 'student' and p.status = 'active'
  ) then
    raise exception 'Student is not enrolled in this course' using errcode = '42501';
  end if;
  -- A quiz that does not exist gets the same answer, so drafts are not revealed.
  select * into quiz from public.quizzes
    where id = p_quiz_id and course_id = p_course_id and is_published;
  if not found then
    raise exception 'Quiz is not published';
  end if;
  if now() < quiz.opens_at or now() >= quiz.closes_at then
    raise exception 'Quiz is not open now';
  end if;
  return quiz;
end;
$$;

revoke all on function public.publish_quiz(text, text, timestamptz, timestamptz) from public, anon;
revoke all on function public.list_published_quizzes(text) from public, anon;
revoke all on function public.require_open_quiz(text, text) from public, anon;
grant execute on function public.publish_quiz(text, text, timestamptz, timestamptz) to authenticated;
grant execute on function public.list_published_quizzes(text) to authenticated;
grant execute on function public.require_open_quiz(text, text) to authenticated;

commit;
