-- US 56: an optional guidelines file for each assignment. Safe to re-run.
-- DEPENDS ON 202612170003_team1_material_storage.sql (the bucket) and
-- 202612270002_team1_assignments_access.sql (who reads assignments). Run them first.
--
-- Users cannot write these columns (202612270002 grants insert on other columns only), so for now
-- only the project administrator can attach a file. It is stored in the course's own folder.
begin;

alter table public.assignments
  add column if not exists guidelines_storage_path text,
  add column if not exists guidelines_file_name text,
  add column if not exists guidelines_content_type text,
  add column if not exists guidelines_file_size_bytes bigint;

-- An assignment can point only to a file of its own course.
alter table public.assignments drop constraint if exists assignments_guidelines_in_course_folder;
alter table public.assignments add constraint assignments_guidelines_in_course_folder
  check (guidelines_storage_path is null or starts_with(guidelines_storage_path, course_id || '/'));

-- assignments RLS applies inside this check: only assignments of the user's own courses are found.
drop policy if exists "course materials enrolled student select" on storage.objects;
drop policy if exists "assignment guidelines member read" on storage.objects;
create policy "assignment guidelines member read" on storage.objects
  for select to authenticated using (
    bucket_id = 'course-materials'
    and exists (
      select 1 from public.assignments a where a.guidelines_storage_path = storage.objects.name
    )
  );

commit;
