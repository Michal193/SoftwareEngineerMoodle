-- Run once in Supabase -> SQL Editor. Table for student & course tasks.
create table if not exists public.tasks (
  id bigint generated always as identity primary key,
  student_id text not null,
  course_id text not null,
  title text not null,
  due_date timestamptz,
  status text not null default 'pending' check (status in ('pending', 'in_progress', 'completed')),
  created_at timestamptz not null default now()
);

create index if not exists idx_tasks_student_course
  on public.tasks (student_id, course_id);

alter table public.tasks enable row level security;

drop policy if exists "tasks read" on public.tasks;
drop policy if exists "tasks insert" on public.tasks;
drop policy if exists "tasks update" on public.tasks;
drop policy if exists "tasks delete" on public.tasks;
drop policy if exists "tasks select own" on public.tasks;
drop policy if exists "tasks insert own" on public.tasks;
drop policy if exists "tasks update own" on public.tasks;
drop policy if exists "tasks delete own" on public.tasks;

create policy "tasks select own"
  on public.tasks for select
  using (auth.uid()::text = student_id);

create policy "tasks insert own"
  on public.tasks for insert
  with check (auth.uid()::text = student_id);

create policy "tasks update own"
  on public.tasks for update
  using (auth.uid()::text = student_id)
  with check (auth.uid()::text = student_id);

create policy "tasks delete own"
  on public.tasks for delete
  using (auth.uid()::text = student_id);