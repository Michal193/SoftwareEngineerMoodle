create table if not exists public.grades (
  id bigint generated always as identity primary key,
  student_id text not null,
  course_id text not null,
  assignment_title text not null,
  score numeric(5, 2) not null check (score >= 0 and score <= 100),
  weight numeric(5, 2) not null default 1 check (weight > 0),
  graded_at timestamptz not null default now()
);

create index if not exists idx_grades_student_course
  on public.grades (student_id, course_id);

alter table public.grades enable row level security;

drop policy if exists "grades read" on public.grades;
drop policy if exists "grades insert" on public.grades;
drop policy if exists "grades update" on public.grades;
drop policy if exists "grades delete" on public.grades;
drop policy if exists "students read own grades" on public.grades;
drop policy if exists "service role inserts grades" on public.grades;
drop policy if exists "service role updates grades" on public.grades;
drop policy if exists "service role deletes grades" on public.grades;

-- Authenticated students can only read their own grade rows
create policy "students read own grades"
  on public.grades
  for select
  to authenticated
  using (auth.uid()::text = student_id);

-- Only server / service_role can insert, update, or delete grades
create policy "service role inserts grades"
  on public.grades
  for insert
  to service_role
  with check (true);

create policy "service role updates grades"
  on public.grades
  for update
  to service_role
  using (true)
  with check (true);

create policy "service role deletes grades"
  on public.grades
  for delete
  to service_role
  using (true);

create or replace function public.get_student_overall_average(p_student_id text)
returns table (
  overall_average numeric(5, 2),
  graded_count bigint
)
language sql
stable
security invoker
as $$
  select
    round(avg(score)::numeric, 2) as overall_average,
    count(*)::bigint as graded_count
  from public.grades
  where student_id = p_student_id;
$$;

create or replace function public.get_course_grade_distribution(p_student_id text)
returns table (
  course_id text,
  course_average numeric(5, 2),
  graded_count bigint,
  min_score numeric(5, 2),
  max_score numeric(5, 2),
  bucket_90_100 bigint,
  bucket_80_89 bigint,
  bucket_70_79 bigint,
  bucket_below_70 bigint
)
language sql
stable
security invoker
as $$
  select
    course_id,
    round(avg(score)::numeric, 2) as course_average,
    count(*)::bigint as graded_count,
    min(score) as min_score,
    max(score) as max_score,
    count(*) filter (where score >= 90)::bigint as bucket_90_100,
    count(*) filter (where score >= 80 and score < 90)::bigint as bucket_80_89,
    count(*) filter (where score >= 70 and score < 80)::bigint as bucket_70_79,
    count(*) filter (where score < 70)::bigint as bucket_below_70
  from public.grades
  where student_id = p_student_id
  group by course_id
  order by course_id;
$$;

revoke all on function public.get_student_overall_average(text) from public, anon;
grant execute on function public.get_student_overall_average(text) to authenticated, service_role;

revoke all on function public.get_course_grade_distribution(text) from public, anon;
grant execute on function public.get_course_grade_distribution(text) to authenticated, service_role;