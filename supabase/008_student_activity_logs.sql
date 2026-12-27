-- Task #184: append-only student activity logs.
-- Safe to re-run.
create table if not exists public.student_activity_logs (
  id bigint generated always as identity primary key,
  student_id text not null,
  course_id text not null,
  material_id text,
  activity_type text not null check (
    activity_type in ('course_view', 'material_view', 'material_click', 'material_download')
  ),
  metadata jsonb,
  created_at timestamptz not null default now()
);

create index if not exists student_activity_logs_student_course_created_idx
  on public.student_activity_logs (student_id, course_id, created_at desc);
create index if not exists student_activity_logs_course_material_created_idx
  on public.student_activity_logs (course_id, material_id, created_at desc);

alter table public.student_activity_logs enable row level security;

-- No enrollment relation or enrollment-verification helper exists in Supabase yet.
-- These policies enforce student ownership only, not course membership. Add an
-- EXISTS check against the authoritative enrollment source to both policies
-- when Team 1/2 provides it. The analytics API separately fails closed until
-- an enrollment verifier is available.
drop policy if exists "student activity select own" on public.student_activity_logs;
drop policy if exists "student activity insert own" on public.student_activity_logs;

revoke all on table public.student_activity_logs from anon;
revoke all on table public.student_activity_logs from authenticated;
grant select, insert on table public.student_activity_logs to authenticated;

create policy "student activity select own"
  on public.student_activity_logs for select to authenticated
  using (auth.uid()::text = student_id);

create policy "student activity insert own"
  on public.student_activity_logs for insert to authenticated
  with check (auth.uid()::text = student_id);
