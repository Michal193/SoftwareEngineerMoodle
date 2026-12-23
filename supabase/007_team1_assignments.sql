-- Task 1 of US #55: assignments table for backend-courses.
-- Safe to re-run.
create table if not exists public.assignments (
  id text primary key,
  course_id text not null,
  topic_id text,
  title text not null check (length(btrim(title)) >= 1),
  instructions text not null check (length(btrim(instructions)) >= 1),
  due_date timestamptz not null,
  created_by text,
  created_at timestamptz not null default now()
);

create index if not exists assignments_course_due_date_idx
  on public.assignments (course_id, due_date);

alter table public.assignments enable row level security;

drop policy if exists "assignments select authenticated" on public.assignments;
drop policy if exists "assignments insert service" on public.assignments;
drop policy if exists "assignments update service" on public.assignments;

revoke all on table public.assignments from anon;
revoke all on table public.assignments from authenticated;
grant select on table public.assignments to authenticated;
grant insert, update on table public.assignments to service_role;

create policy "assignments select authenticated"
  on public.assignments for select to authenticated
  using ((select auth.uid()) is not null);

create policy "assignments insert service"
  on public.assignments for insert to service_role
  with check (auth.role() = 'service_role');

create policy "assignments update service"
  on public.assignments for update to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');
