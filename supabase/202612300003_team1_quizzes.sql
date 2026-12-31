-- US 59 / Task 1: lecturer-managed multiple-choice quizzes.
-- Safe to re-run. Depends on 202612140002_course_memberships.sql and
-- 202612160002_ai_feedback.sql (public.is_course_staff).
begin;

create table if not exists public.quizzes (
  id text primary key default gen_random_uuid()::text,
  course_id text not null,
  title text not null check (length(btrim(title)) >= 1),
  created_by text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.quiz_questions (
  id text primary key default gen_random_uuid()::text,
  quiz_id text not null references public.quizzes(id) on delete cascade,
  question_text text not null check (length(btrim(question_text)) >= 1),
  position integer not null check (position >= 0),
  created_at timestamptz not null default now(),
  constraint quiz_questions_quiz_position_unique unique (quiz_id, position)
);

create table if not exists public.quiz_options (
  id text primary key default gen_random_uuid()::text,
  question_id text not null references public.quiz_questions(id) on delete cascade,
  option_text text not null check (length(btrim(option_text)) >= 1),
  is_correct boolean not null default false,
  position integer not null check (position >= 0),
  created_at timestamptz not null default now(),
  constraint quiz_options_question_position_unique unique (question_id, position)
);

create index if not exists quizzes_course_created_idx
  on public.quizzes (course_id, created_at, id);
create unique index if not exists quiz_options_one_correct_per_question_idx
  on public.quiz_options (question_id) where is_correct;

alter table public.quizzes enable row level security;
alter table public.quiz_questions enable row level security;
alter table public.quiz_options enable row level security;

revoke all on table public.quizzes, public.quiz_questions, public.quiz_options
  from public, anon, authenticated;
grant select on table public.quizzes, public.quiz_questions, public.quiz_options
  to authenticated;

drop policy if exists "quizzes read course staff" on public.quizzes;
create policy "quizzes read course staff"
  on public.quizzes for select to authenticated
  using (public.is_course_staff(course_id));

drop policy if exists "quiz questions read course staff" on public.quiz_questions;
create policy "quiz questions read course staff"
  on public.quiz_questions for select to authenticated
  using (exists (
    select 1 from public.quizzes q
    where q.id = quiz_questions.quiz_id
      and public.is_course_staff(q.course_id)
  ));

drop policy if exists "quiz options read course staff" on public.quiz_options;
create policy "quiz options read course staff"
  on public.quiz_options for select to authenticated
  using (exists (
    select 1
    from public.quiz_questions qn
    join public.quizzes q on q.id = qn.quiz_id
    where qn.id = quiz_options.question_id
      and public.is_course_staff(q.course_id)
  ));

-- A single RPC transaction prevents half-created quiz trees. Authenticated
-- users cannot write directly to any of the three tables.
create or replace function public.create_course_quiz(
  p_course_id text,
  p_title text,
  p_questions jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, auth
as $$
declare
  created_quiz public.quizzes;
  question_item jsonb;
  option_item jsonb;
  question_id text;
  question_position integer;
  option_position integer;
  correct_count integer;
begin
  if auth.uid() is null or not public.is_course_staff(p_course_id) then
    raise exception 'Quiz creator is not course staff' using errcode = '42501';
  end if;
  if p_course_id is null or length(btrim(p_course_id)) = 0 then
    raise exception 'course_id must not be blank' using errcode = '22023';
  end if;
  if p_title is null or length(btrim(p_title)) = 0 then
    raise exception 'title must not be blank' using errcode = '22023';
  end if;
  if jsonb_typeof(p_questions) is distinct from 'array' then
    raise exception 'questions must be an array' using errcode = '22023';
  end if;
  if jsonb_array_length(p_questions) < 1 then
    raise exception 'questions must contain at least one question' using errcode = '22023';
  end if;

  for question_item, question_position in
    select item.value, (item.ordinality - 1)::integer
    from jsonb_array_elements(p_questions) with ordinality as item(value, ordinality)
  loop
    if jsonb_typeof(question_item) is distinct from 'object'
      or jsonb_typeof(question_item -> 'question_text') is distinct from 'string'
      or length(btrim(question_item ->> 'question_text')) = 0 then
      raise exception 'question_text must not be blank' using errcode = '22023';
    end if;
    if jsonb_typeof(question_item -> 'options') is distinct from 'array' then
      raise exception 'options must be an array' using errcode = '22023';
    end if;
    if jsonb_array_length(question_item -> 'options') < 2 then
      raise exception 'each question needs at least two options' using errcode = '22023';
    end if;

    correct_count := 0;
    for option_item in
      select item.value
      from jsonb_array_elements(question_item -> 'options') as item(value)
    loop
      if jsonb_typeof(option_item) is distinct from 'object'
        or jsonb_typeof(option_item -> 'option_text') is distinct from 'string'
        or length(btrim(option_item ->> 'option_text')) = 0 then
        raise exception 'option_text must not be blank' using errcode = '22023';
      end if;
      if option_item ? 'is_correct'
        and jsonb_typeof(option_item -> 'is_correct') is distinct from 'boolean' then
        raise exception 'is_correct must be a boolean' using errcode = '22023';
      end if;
      if coalesce((option_item ->> 'is_correct')::boolean, false) then
        correct_count := correct_count + 1;
      end if;
    end loop;
    if correct_count <> 1 then
      raise exception 'each question needs exactly one correct option' using errcode = '22023';
    end if;
  end loop;

  insert into public.quizzes (course_id, title, created_by)
  values (p_course_id, btrim(p_title), auth.uid()::text)
  returning * into created_quiz;

  for question_item, question_position in
    select item.value, (item.ordinality - 1)::integer
    from jsonb_array_elements(p_questions) with ordinality as item(value, ordinality)
  loop
    insert into public.quiz_questions (quiz_id, question_text, position)
    values (
      created_quiz.id,
      btrim(question_item ->> 'question_text'),
      question_position
    )
    returning id into question_id;

    for option_item, option_position in
      select item.value, (item.ordinality - 1)::integer
      from jsonb_array_elements(question_item -> 'options')
        with ordinality as item(value, ordinality)
    loop
      insert into public.quiz_options (question_id, option_text, is_correct, position)
      values (
        question_id,
        btrim(option_item ->> 'option_text'),
        coalesce((option_item ->> 'is_correct')::boolean, false),
        option_position
      );
    end loop;
  end loop;

  return jsonb_build_object(
    'id', created_quiz.id,
    'course_id', created_quiz.course_id,
    'title', created_quiz.title,
    'created_by', created_quiz.created_by,
    'created_at', created_quiz.created_at,
    'questions', coalesce((
      select jsonb_agg(
        jsonb_build_object(
          'id', qn.id,
          'quiz_id', qn.quiz_id,
          'question_text', qn.question_text,
          'position', qn.position,
          'created_at', qn.created_at,
          'options', coalesce((
            select jsonb_agg(
              jsonb_build_object(
                'id', op.id,
                'question_id', op.question_id,
                'option_text', op.option_text,
                'is_correct', op.is_correct,
                'position', op.position,
                'created_at', op.created_at
              ) order by op.position
            )
            from public.quiz_options op
            where op.question_id = qn.id
          ), '[]'::jsonb)
        ) order by qn.position
      )
      from public.quiz_questions qn
      where qn.quiz_id = created_quiz.id
    ), '[]'::jsonb)
  );
end;
$$;

revoke all on function public.create_course_quiz(text, text, jsonb) from public, anon;
grant execute on function public.create_course_quiz(text, text, jsonb) to authenticated;

commit;
