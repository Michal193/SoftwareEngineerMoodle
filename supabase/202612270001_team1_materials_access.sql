-- AB#262: course content is protected by course membership, in the database itself.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON 202612140002_course_memberships.sql, 202612160002_ai_feedback.sql (is_course_staff),
-- 202612170001, 202612170002 and 202612170003 (topics, materials, bucket). Run them first.
--
-- Access model (backend-courses uses the anon key + the user's own token, no service_role key):
--   * Active members of a course read its topics and materials, and may open its files.
--   * Active lecturers / teaching assistants of a course add topics and materials to it, and
--     move a material between topics of the same course. Nothing else can be changed.
--   * Files are still uploaded only by the dedicated uploader user, into a folder named after the
--     course: <course_id>/<material_id>.<extension>. A material may point only to a file in its own
--     course's folder. Materials saved before this migration were written only by service_role, so
--     their older paths (without a folder) stay valid, but no new material can point to them.
begin;

-- topics
revoke all on public.topics from anon;
grant select on public.topics to authenticated;
grant insert (course_id, title) on public.topics to authenticated;

drop policy if exists "topics read" on public.topics;
drop policy if exists "topics read members" on public.topics;
-- course_memberships RLS shows only the caller's own rows, and only while her account is active.
create policy "topics read members" on public.topics
  for select to authenticated using (
    exists (
      select 1 from public.course_memberships m
      where m.course_id = topics.course_id and m.user_id = (select auth.uid())
    )
  );

drop policy if exists "topics insert staff" on public.topics;
create policy "topics insert staff" on public.topics
  for insert to authenticated with check (public.is_course_staff(course_id));

-- materials
revoke all on public.materials from anon;
grant select, insert on public.materials to authenticated;
grant update (topic_id) on public.materials to authenticated;

drop policy if exists "materials read" on public.materials;
drop policy if exists "materials read members" on public.materials;
create policy "materials read members" on public.materials
  for select to authenticated using (
    exists (
      select 1 from public.course_memberships m
      where m.course_id = materials.course_id and m.user_id = (select auth.uid())
    )
  );

drop policy if exists "materials insert staff" on public.materials;
create policy "materials insert staff" on public.materials
  for insert to authenticated with check (
    public.is_course_staff(course_id)
    -- The file must be directly inside this course's folder. Without this check, staff could
    -- point to a file of another course and open it to their own course.
    and (storage_path is null or (
      starts_with(storage_path, course_id || '/')
      and substr(storage_path, length(course_id) + 2) ~ '^[^/]+$'
    ))
    and (topic_id is null or exists (
      select 1 from public.topics t
      where t.id = materials.topic_id and t.course_id = materials.course_id
    ))
  );

drop policy if exists "materials update staff" on public.materials;
create policy "materials update staff" on public.materials
  for update to authenticated
  using (public.is_course_staff(course_id))
  with check (
    public.is_course_staff(course_id)
    and (topic_id is null or exists (
      select 1 from public.topics t
      where t.id = materials.topic_id and t.course_id = materials.course_id
    ))
  );

-- Files. A download link is signed with the member's own token, so she needs read access.
-- materials RLS applies inside this check: only materials of her own courses are found, and the
-- insert policy above guarantees that a material points only to a file of its own course.
drop policy if exists "course materials member read" on storage.objects;
create policy "course materials member read" on storage.objects
  for select to authenticated using (
    bucket_id = 'course-materials'
    and exists (
      select 1 from public.materials m where m.storage_path = storage.objects.name
    )
  );

-- Supabase Storage deletes only files that the user can also read (cleanup after a failed upload).
drop policy if exists "course materials uploader read" on storage.objects;
create policy "course materials uploader read" on storage.objects
  for select to authenticated using (
    bucket_id = 'course-materials'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );

commit;
