-- Task 1 of US #60: submissions for backend-courses.
-- Safe to re-run. Reads remain denied until Team Core's verified lecturer/course
-- authorization contract is reflected in the RLS policy.
create table if not exists public.submissions (
  id text primary key,
  assignment_id text not null,
  course_id text not null,
  student_id text not null,
  student_name text not null,
  file_name text,
  storage_path text,
  file_url text,
  submitted_at timestamptz not null default now()
);

create index if not exists submissions_course_assignment_submitted_idx
  on public.submissions (course_id, assignment_id, submitted_at);

alter table public.submissions enable row level security;

drop policy if exists "submissions select lecturer course" on public.submissions;

revoke all on table public.submissions from anon;
revoke all on table public.submissions from authenticated;

-- TODO: replace this deny-all policy once Team Core's lecturer/course RLS contract is merged.
create policy "submissions select lecturer course"
  on public.submissions for select to authenticated
  using (false);
