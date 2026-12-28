-- AB#277: assignments are protected by course membership, in the database itself.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON 007_team1_assignments.sql, 202612140002_course_memberships.sql,
-- 202612160002_ai_feedback.sql (is_course_staff) and 202612270001_team1_materials_access.sql.
-- Run them first. If 007 is ever run again, run this file again after it.
--
-- Access model (backend-courses uses the anon key + the user's own token, no service_role key):
--   * Active members of a course read its assignments.
--   * Active lecturers / teaching assistants of a course publish assignments in it, in their own
--     name. Published assignments cannot be changed or deleted by users.
-- The submissions table is protected by its own migration (US 60).
begin;

revoke all on public.assignments from anon, authenticated;
grant select on public.assignments to authenticated;
-- created_at is filled by the database and cannot be chosen.
grant insert (id, course_id, topic_id, title, instructions, due_date, created_by)
  on public.assignments to authenticated;

drop policy if exists "assignments select authenticated" on public.assignments;
drop policy if exists "assignments read members" on public.assignments;
-- course_memberships RLS shows only the caller's own rows, and only while her account is active.
create policy "assignments read members" on public.assignments
  for select to authenticated using (
    exists (
      select 1 from public.course_memberships m
      where m.course_id = assignments.course_id and m.user_id = (select auth.uid())
    )
  );

drop policy if exists "assignments insert staff" on public.assignments;
create policy "assignments insert staff" on public.assignments
  for insert to authenticated with check (
    public.is_course_staff(course_id)
    and created_by = (select auth.uid())::text
    and (topic_id is null or exists (
      select 1 from public.topics t
      where t.id = assignments.topic_id and t.course_id = assignments.course_id
    ))
  );

commit;
