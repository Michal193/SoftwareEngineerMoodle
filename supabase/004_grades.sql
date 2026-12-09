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
create policy "grades read" on public.grades for select using (true);
create policy "grades insert" on public.grades for insert with check (true);
create policy "grades update" on public.grades for update using (true);

create or replace function public.get_student_overall_average(p_student_id text)
returns table (
  overall_average numeric(5, 2),
  graded_count bigint
)
language sql
stable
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