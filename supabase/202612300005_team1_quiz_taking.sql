-- AB#272 (US 67): students answer a quiz, their answers are saved as a draft, and a submitted quiz is locked.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON the quiz tables of AB#267 and 202612300004_team1_quiz_publish.sql (require_open_quiz).
--
-- Access model (backend-courses uses the anon key + the student's own token, no service_role key):
--   * A student reads only her own submission and answers. Nobody writes to the tables directly.
--   * take_quiz(), save_quiz_answers() and submit_quiz() always act for the signed-in student (auth.uid()).
--     They never return is_correct.
--   * The window check and the save are one transaction, and the database clock decides.
-- backend-courses recognizes the messages of "raise exception" below: change them together.
begin;

create table if not exists public.quiz_submissions (
  id text primary key default gen_random_uuid()::text,
  quiz_id text not null references public.quizzes(id), -- a quiz with submissions cannot be deleted
  student_id uuid not null references public.profiles(id) on delete cascade,
  status text not null default 'in_progress' check (status in ('in_progress', 'submitted')),
  started_at timestamptz not null default now(),
  submitted_at timestamptz,
  unique (quiz_id, student_id),
  check ((status = 'submitted') = (submitted_at is not null))
);

create table if not exists public.quiz_answers (
  submission_id text not null references public.quiz_submissions(id) on delete cascade,
  question_id text not null references public.quiz_questions(id),
  option_id text not null references public.quiz_options(id),
  updated_at timestamptz not null default now(),
  unique (submission_id, question_id)
);

alter table public.quiz_submissions enable row level security;
alter table public.quiz_answers enable row level security;
revoke all on public.quiz_submissions, public.quiz_answers from public, anon, authenticated;
grant select on public.quiz_submissions, public.quiz_answers to authenticated;

drop policy if exists "quiz_submissions read own" on public.quiz_submissions;
create policy "quiz_submissions read own" on public.quiz_submissions
  for select to authenticated using (student_id = (select auth.uid()));

drop policy if exists "quiz_answers read own" on public.quiz_answers;
create policy "quiz_answers read own" on public.quiz_answers
  for select to authenticated using (
    exists (
      select 1 from public.quiz_submissions s
      where s.id = quiz_answers.submission_id and s.student_id = (select auth.uid())
    )
  );

-- A submitted quiz never changes, also not from the SQL Editor.
create or replace function public.lock_submitted_quiz()
returns trigger language plpgsql set search_path = '' as $$
begin
  if old.status = 'submitted' then
    raise exception 'Quiz was already submitted';
  end if;
  return new;
end;
$$;

create or replace function public.lock_submitted_quiz_answers()
returns trigger language plpgsql set search_path = '' as $$
begin
  if exists (
    select 1 from public.quiz_submissions
    where status = 'submitted'
      and id in (case when tg_op <> 'INSERT' then old.submission_id end,
                 case when tg_op <> 'DELETE' then new.submission_id end)
  ) then
    raise exception 'Quiz was already submitted';
  end if;
  return case when tg_op = 'DELETE' then old else new end;
end;
$$;

drop trigger if exists quiz_submissions_lock on public.quiz_submissions;
create trigger quiz_submissions_lock before update on public.quiz_submissions
  for each row execute function public.lock_submitted_quiz();
drop trigger if exists quiz_answers_lock on public.quiz_answers;
create trigger quiz_answers_lock before insert or update or delete on public.quiz_answers
  for each row execute function public.lock_submitted_quiz_answers();

-- Internal: the student's open draft, created on first use. The row stays locked until the end of the
-- transaction, so a save and a submit that arrive together cannot mix.
create or replace function public.open_quiz_draft(p_course_id text, p_quiz_id text)
returns public.quiz_submissions language plpgsql security definer set search_path = '' as $$
declare
  draft public.quiz_submissions;
begin
  select s.* into draft
    from public.quiz_submissions s join public.quizzes q on q.id = s.quiz_id
    where s.quiz_id = p_quiz_id and q.course_id = p_course_id and s.student_id = auth.uid()
    for update of s;
  if draft.status = 'submitted' then
    raise exception 'Quiz was already submitted';
  end if;
  perform public.require_open_quiz(p_course_id, p_quiz_id);
  if draft.id is null then
    insert into public.quiz_submissions (quiz_id, student_id) values (p_quiz_id, auth.uid())
      on conflict (quiz_id, student_id) do nothing;
    select * into draft from public.quiz_submissions
      where quiz_id = p_quiz_id and student_id = auth.uid() for update;
    if draft.status = 'submitted' then
      raise exception 'Quiz was already submitted';
    end if;
  end if;
  return draft;
end;
$$;

-- Internal: p_answers is {"question id": "option id"}. Questions that are not in it keep their answer.
create or replace function public.store_quiz_answers(p_draft public.quiz_submissions, p_answers jsonb)
returns void language plpgsql security definer set search_path = '' as $$
begin
  if p_answers is null or jsonb_typeof(p_answers) <> 'object' or exists (
    select 1
    from jsonb_each_text(p_answers) a
    where not exists (
      select 1
      from public.quiz_questions q join public.quiz_options o on o.question_id = q.id
      where q.quiz_id = p_draft.quiz_id and q.id = a.key and o.id = a.value
    )
  ) then
    raise exception 'Answer does not belong to this quiz';
  end if;
  insert into public.quiz_answers as saved (submission_id, question_id, option_id)
    select p_draft.id, a.key, a.value from jsonb_each_text(p_answers) a
    on conflict (submission_id, question_id) do update
      set option_id = excluded.option_id, updated_at = now()
      where saved.option_id <> excluded.option_id;
end;
$$;

-- The questions without the correct answers, and what the student already answered.
-- A student who submitted can open her quiz again, for reading only, also after it closed.
create or replace function public.take_quiz(p_course_id text, p_quiz_id text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  mine public.quiz_submissions;
begin
  select s.* into mine
    from public.quiz_submissions s
    join public.list_published_quizzes(p_course_id) q on q.id = s.quiz_id
    where s.quiz_id = p_quiz_id and s.student_id = auth.uid() and s.status = 'submitted';
  if not found then
    mine := public.open_quiz_draft(p_course_id, p_quiz_id);
  end if;
  return (
    select jsonb_build_object(
      'id', q.id, 'course_id', q.course_id, 'title', q.title,
      'opens_at', q.opens_at, 'closes_at', q.closes_at,
      'status', mine.status, 'started_at', mine.started_at, 'submitted_at', mine.submitted_at,
      'answers', (
        select coalesce(jsonb_object_agg(a.question_id, a.option_id), '{}')
        from public.quiz_answers a where a.submission_id = mine.id
      ),
      'questions', (
        select coalesce(jsonb_agg(jsonb_build_object(
          'id', qq.id, 'position', qq.position, 'question_text', qq.question_text,
          'options', (
            select coalesce(jsonb_agg(jsonb_build_object(
              'id', o.id, 'position', o.position, 'option_text', o.option_text
            ) order by o.position, o.id), '[]')
            from public.quiz_options o where o.question_id = qq.id
          )
        ) order by qq.position, qq.id), '[]')
        from public.quiz_questions qq where qq.quiz_id = q.id
      )
    )
    from public.quizzes q where q.id = p_quiz_id
  );
end;
$$;

create or replace function public.save_quiz_answers(p_course_id text, p_quiz_id text, p_answers jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  draft public.quiz_submissions;
begin
  draft := public.open_quiz_draft(p_course_id, p_quiz_id);
  perform public.store_quiz_answers(draft, p_answers);
  return jsonb_build_object(
    'saved_at', now(),
    'answered_count', (select count(*) from public.quiz_answers where submission_id = draft.id)
  );
end;
$$;

-- Saves the last answers and locks the quiz, both or neither.
create or replace function public.submit_quiz(p_course_id text, p_quiz_id text, p_answers jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  draft public.quiz_submissions;
begin
  draft := public.open_quiz_draft(p_course_id, p_quiz_id);
  perform public.store_quiz_answers(draft, p_answers);
  update public.quiz_submissions set status = 'submitted', submitted_at = now()
    where id = draft.id returning * into draft;
  return jsonb_build_object(
    'submission_id', draft.id, 'quiz_id', draft.quiz_id, 'submitted_at', draft.submitted_at,
    'answered_count', (select count(*) from public.quiz_answers where submission_id = draft.id),
    'question_count', (select count(*) from public.quiz_questions where quiz_id = draft.quiz_id)
  );
end;
$$;

revoke all on function public.lock_submitted_quiz() from public, anon, authenticated;
revoke all on function public.lock_submitted_quiz_answers() from public, anon, authenticated;
revoke all on function public.open_quiz_draft(text, text) from public, anon, authenticated;
revoke all on function public.store_quiz_answers(public.quiz_submissions, jsonb) from public, anon, authenticated;
revoke all on function public.take_quiz(text, text) from public, anon;
revoke all on function public.save_quiz_answers(text, text, jsonb) from public, anon;
revoke all on function public.submit_quiz(text, text, jsonb) from public, anon;
grant execute on function public.take_quiz(text, text) to authenticated;
grant execute on function public.save_quiz_answers(text, text, jsonb) to authenticated;
grant execute on function public.submit_quiz(text, text, jsonb) to authenticated;

commit;
