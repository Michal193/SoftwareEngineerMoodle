-- AB#136. Apply after the profiles and course memberships migrations.
begin;

create table if not exists public.practice_attempts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  course_id text not null check (length(btrim(course_id)) between 1 and 100),
  topic_id text check (length(btrim(topic_id)) between 1 and 100),
  mode text not null check (mode in ('practice', 'exam')),
  source text not null check (source in ('demo', 'course')),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '2 hours'),
  submitted_at timestamptz,
  answers jsonb check (jsonb_typeof(answers) = 'array'),
  result jsonb check (jsonb_typeof(result) = 'object'),
  check ((mode = 'practice') = (topic_id is not null)),
  check ((submitted_at is null) = (answers is null) and (submitted_at is null) = (result is null))
);

create index if not exists practice_attempts_user_course_idx
  on public.practice_attempts (user_id, course_id);

create table if not exists public.practice_attempt_questions (
  attempt_id uuid not null references public.practice_attempts(id) on delete cascade,
  position integer not null check (position between 0 and 9),
  question text not null check (length(btrim(question)) between 1 and 1000),
  options text[] not null check (cardinality(options) = 4 and array_position(options, null) is null),
  correct_option integer not null check (correct_option between 0 and 3),
  explanation text check (length(btrim(explanation)) between 1 and 1000),
  primary key (attempt_id, position)
);

alter table public.practice_attempts enable row level security;
alter table public.practice_attempt_questions enable row level security;
revoke all on public.practice_attempts, public.practice_attempt_questions
  from public, anon, authenticated, service_role;

create or replace function public.can_access_practice_attempt(
  p_user_id uuid, p_source text, p_course_id text
)
returns boolean language sql stable set search_path = '' as $$
  select exists (
    select 1 from public.profiles p
    where p.id = p_user_id and p.status = 'active'
      and (
        p_source = 'demo'
        or (p_source = 'course' and exists (
          select 1 from public.course_memberships m
          where m.user_id = p.id and m.course_id = p_course_id and m.role = 'student'
        ))
      )
  );
$$;
revoke all on function public.can_access_practice_attempt(uuid, text, text)
  from public, anon, authenticated, service_role;

create or replace function public.create_practice_attempt(
  p_user_id uuid, p_course_id text, p_topic_id text, p_mode text, p_source text, p_questions jsonb
)
returns uuid language plpgsql security definer set search_path = '' as $$
declare
  v_attempt_id uuid;
begin
  if not public.can_access_practice_attempt(p_user_id, p_source, p_course_id) then
    raise sqlstate 'PT403' using message = 'Practice course unavailable';
  end if;

  if jsonb_typeof(p_questions) is distinct from 'array' then
    raise exception 'Expected a practice question array';
  end if;
  if jsonb_array_length(p_questions) is distinct from
      (case p_mode when 'practice' then 5 when 'exam' then 10 end) then
    raise exception 'Invalid practice question count';
  end if;

  insert into public.practice_attempts (user_id, course_id, topic_id, mode, source)
  values (p_user_id, p_course_id, p_topic_id, p_mode, p_source)
  returning id into v_attempt_id;

  insert into public.practice_attempt_questions
    (attempt_id, position, question, options, correct_option, explanation)
  select v_attempt_id, q.ordinality - 1, q.item ->> 'question',
    array(select jsonb_array_elements_text(q.item -> 'options')),
    (q.item ->> 'correct_option')::integer, q.item ->> 'explanation'
  from jsonb_array_elements(p_questions) with ordinality as q(item, ordinality);

  return v_attempt_id;
end;
$$;
revoke all on function public.create_practice_attempt(uuid, text, text, text, text, jsonb)
  from public, anon, authenticated, service_role;
grant execute on function public.create_practice_attempt(uuid, text, text, text, text, jsonb)
  to service_role;

create or replace function public.submit_practice_attempt(
  p_attempt_id uuid, p_user_id uuid, p_answers jsonb
)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  v_attempt public.practice_attempts%rowtype;
  v_total integer;
  v_correct integer;
  v_wrong jsonb;
  v_result jsonb;
begin
  -- Serialize submissions so retries and simultaneous requests return the first result.
  select * into v_attempt from public.practice_attempts
  where id = p_attempt_id and user_id = p_user_id
  for update;
  if not found or v_attempt.expires_at <= clock_timestamp()
      or not public.can_access_practice_attempt(p_user_id, v_attempt.source, v_attempt.course_id) then
    raise sqlstate 'PT404' using message = 'Practice attempt not found';
  end if;
  if v_attempt.submitted_at is not null then
    return v_attempt.result;
  end if;

  v_total := case v_attempt.mode when 'practice' then 5 else 10 end;
  if jsonb_typeof(p_answers) is distinct from 'array' then
    raise sqlstate 'PT422' using message = 'Invalid practice answers';
  end if;
  if jsonb_array_length(p_answers) <> v_total or exists (
    select 1 from jsonb_array_elements(p_answers) a(value)
    where a.value not in ('null'::jsonb, '0'::jsonb, '1'::jsonb, '2'::jsonb, '3'::jsonb)
  ) then
    raise sqlstate 'PT422' using message = 'Invalid practice answers';
  end if;

  with graded as (
    select q.*, (p_answers ->> q.position)::numeric::integer as answer
    from public.practice_attempt_questions q
    where q.attempt_id = p_attempt_id
  )
  select count(*) filter (where answer = correct_option),
    coalesce(jsonb_agg(jsonb_build_object(
      'questionId', position, 'questionText', question,
      'studentAnswer', coalesce(options[answer + 1], ''),
      'correctAnswer', options[correct_option + 1], 'explanation', explanation
    ) order by position) filter (where answer is distinct from correct_option), '[]'::jsonb)
  into v_correct, v_wrong
  from graded;

  v_result := jsonb_build_object(
    'correct', v_correct, 'total', v_total, 'percentage', round(v_correct * 100.0 / v_total),
    'wrongAnswers', v_wrong
  );
  update public.practice_attempts
  set submitted_at = clock_timestamp(), answers = p_answers, result = v_result
  where id = p_attempt_id;
  return v_result;
end;
$$;
revoke all on function public.submit_practice_attempt(uuid, uuid, jsonb)
  from public, anon, authenticated, service_role;
grant execute on function public.submit_practice_attempt(uuid, uuid, jsonb) to service_role;

commit;
