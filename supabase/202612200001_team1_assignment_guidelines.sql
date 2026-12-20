-- US 56: optional guidelines metadata for course assignments.
-- Confirm this filename/number with Tamar before merging.
-- US 55 currently grants every authenticated user assignment SELECT access
-- (policy "assignments select authenticated" uses (true)); confirm the intended
-- enrollment-scoped policy with Tamar before relying on database RLS for reads.
-- The course-materials bucket has no Storage SELECT policy today. Confirm a
-- secure read policy before enabling browser access to stored guideline files.
alter table if exists public.assignments
  add column if not exists guidelines_storage_path text,
  add column if not exists guidelines_file_name text,
  add column if not exists guidelines_content_type text,
  add column if not exists guidelines_file_size_bytes bigint;
