-- AB#278 (US 115): append-only log of every grade / feedback save, readable by admins only.
-- Run in Supabase -> SQL Editor. Safe to re-run (existing log rows are kept).
-- DEPENDS ON 004_profiles.sql, 007_team1_assignments.sql and 202612160002_ai_feedback.sql
-- (is_course_staff). Run them first.
--
-- Access model (the database enforces it):
--   * Active admins (public.profiles) read the log. Students, lecturers, teaching assistants,
--     blocked admins and anon cannot.
--   * Nobody inserts directly, not even service_role. The only way in is
--     public.log_grade_save(), which no API role may call: the "save grade" database function
--     of AB#279 will call it, so the grade and its log row are saved together or not at all.
--   * Nobody changes or deletes a row: a trigger refuses it even for the table owner.
--
-- No foreign keys, on purpose (same as public.audit_log): the log must survive a deleted
-- submission, assignment or user. The ids are text, like in assignments and submissions.
begin;

create table if not exists public.grade_audit_logs (
  id                bigint generated always as identity primary key,
  submission_id     text not null check (length(btrim(submission_id)) >= 1),
  assignment_id     text not null check (length(btrim(assignment_id)) >= 1),
  student_id        text not null check (length(btrim(student_id)) >= 1),
  actor_user_id     uuid not null, -- the grader, always auth.uid()
  action            text not null check (action in ('grade_change', 'feedback_change', 'resave')),
  previous_grade    numeric(5, 2) check (previous_grade between 0 and 100),
  new_grade         numeric(5, 2) check (new_grade between 0 and 100),
  previous_feedback text,
  new_feedback      text,
  created_at        timestamptz not null default now()
);

comment on table public.grade_audit_logs is
  'Append-only log of grade and feedback saves (US 115 / AB#278). Admins read, nobody edits.';

create index if not exists grade_audit_logs_submission_idx on public.grade_audit_logs (submission_id);
create index if not exists grade_audit_logs_created_at_idx on public.grade_audit_logs (created_at);

-- Append-only -------------------------------------------------------------------------------
create or replace function public.grade_audit_logs_block_change()
returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception 'grade_audit_logs is append-only: % is not allowed', tg_op using errcode = '42501';
end;
$$;
revoke all on function public.grade_audit_logs_block_change() from public, anon, authenticated, service_role;

-- A statement trigger also covers TRUNCATE, and refuses even when no row matches.
drop trigger if exists grade_audit_logs_append_only on public.grade_audit_logs;
create trigger grade_audit_logs_append_only
  before update or delete or truncate on public.grade_audit_logs
  for each statement execute function public.grade_audit_logs_block_change();

-- Read: active admins only ------------------------------------------------------------------
alter table public.grade_audit_logs enable row level security;
revoke all on table public.grade_audit_logs from public, anon, authenticated, service_role;
grant select on table public.grade_audit_logs to authenticated;

drop policy if exists "grade_audit_logs read admin" on public.grade_audit_logs;
create policy "grade_audit_logs read admin" on public.grade_audit_logs
  for select to authenticated using (
    exists (
      select 1 from public.profiles p
      where p.id = (select auth.uid()) and p.role = 'admin' and p.status = 'active'
    )
  );

-- Write: one function, for the save function of AB#279 --------------------------------------
-- The grader comes from the token and the time from the database, never from a parameter.
create or replace function public.log_grade_save(
  p_submission_id     text,
  p_assignment_id     text,
  p_student_id        text,
  p_previous_grade    numeric,
  p_new_grade         numeric,
  p_previous_feedback text,
  p_new_feedback      text
)
returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  new_id bigint;
begin
  -- Also refuses when there is no logged-in user or no such assignment.
  if not exists (
    select 1 from public.assignments a
    where a.id = p_assignment_id and public.is_course_staff(a.course_id)
  ) then
    raise exception 'Only active staff of the course can save grades' using errcode = '42501';
  end if;

  insert into public.grade_audit_logs (submission_id, assignment_id, student_id, actor_user_id, action,
                                       previous_grade, new_grade, previous_feedback, new_feedback)
  values (p_submission_id, p_assignment_id, p_student_id, auth.uid(),
          case when p_new_grade is distinct from p_previous_grade then 'grade_change'
               when p_new_feedback is distinct from p_previous_feedback then 'feedback_change'
               else 'resave' end,
          p_previous_grade, p_new_grade, p_previous_feedback, p_new_feedback)
  returning id into new_id;
  return new_id;
end;
$$;

comment on function public.log_grade_save(text, text, text, numeric, numeric, text, text) is
  'AB#278: the only way to add a row to grade_audit_logs. Called by the save function of AB#279.';
revoke all on function public.log_grade_save(text, text, text, numeric, numeric, text, text)
  from public, anon, authenticated, service_role;

commit;
