-- US 56: optional guidelines metadata for course assignments.
-- Confirm this filename/number with Tamar before merging.
-- Limit assignment and guideline reads to students enrolled in the course.
begin;

alter table if exists public.assignments
  add column if not exists guidelines_storage_path text,
  add column if not exists guidelines_file_name text,
  add column if not exists guidelines_content_type text,
  add column if not exists guidelines_file_size_bytes bigint;

drop policy if exists "assignments select authenticated" on public.assignments;
create policy "assignments select authenticated"
  on public.assignments for select to authenticated
  using (
    exists (
      select 1
      from public.course_memberships m
      where m.course_id = assignments.course_id
        and m.user_id = (select auth.uid())
        and m.role = 'student'
    )
  );

drop policy if exists "course materials enrolled student select" on storage.objects;
create policy "course materials enrolled student select"
  on storage.objects
  for select
  to authenticated
  using (
    bucket_id = 'course-materials'
    and exists (
      select 1
      from public.assignments a
      join public.course_memberships m on m.course_id = a.course_id
      where a.guidelines_storage_path = storage.objects.name
        and m.user_id = (select auth.uid())
        and m.role = 'student'
    )
  );

commit;
