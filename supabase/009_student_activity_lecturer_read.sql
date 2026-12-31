-- Allow active lecturers to read activity from their assigned courses only.
-- Depends on 004_profiles.sql, 008_student_activity_logs.sql, and
-- 202612140002_course_memberships.sql.
-- Safe to re-run.

drop policy if exists "lecturer read course activity" on public.student_activity_logs;

create policy "lecturer read course activity"
  on public.student_activity_logs
  for select to authenticated
  using (
    exists (
      select 1
      from public.course_memberships m
      join public.profiles p on p.id = m.user_id
      where m.course_id = student_activity_logs.course_id
        and m.user_id = (select auth.uid())
        and m.role = 'lecturer'
        and p.role = 'lecturer'
        and p.status = 'active'
    )
  );
