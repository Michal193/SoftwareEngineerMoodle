-- Task 1 of US #60: submissions for backend-courses.
-- Safe to re-run. The following access migration replaces deny-all policies once
-- profiles and course memberships are available.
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

revoke all on table public.submissions from public, anon, authenticated;
grant select on table public.submissions to authenticated;

create policy "submissions select lecturer course"
  on public.submissions for select to authenticated
  using (false);

insert into storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
values (
  'submissions',
  'submissions',
  false,
  5242880,
  null
)
on conflict (id) do update
set
  name = excluded.name,
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "submission files staff read" on storage.objects;
create policy "submission files staff read"
  on storage.objects
  for select
  to authenticated
  using (false);
