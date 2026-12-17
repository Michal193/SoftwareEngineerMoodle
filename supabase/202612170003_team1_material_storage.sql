alter table if exists public.materials
  add column if not exists storage_path text;

alter table if exists public.materials
  add column if not exists file_size_bytes bigint;

alter table if exists public.materials
  add column if not exists content_type text;

insert into storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
values (
  'course-materials',
  'course-materials',
  false,
  26214400,
  array[
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-powerpoint',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'application/vnd.ms-excel',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'text/plain',
    'text/csv'
  ]
)
on conflict (id) do update
set
  name = excluded.name,
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "course materials uploader insert" on storage.objects;
create policy "course materials uploader insert"
  on storage.objects
  for insert
  to authenticated
  with check (
    bucket_id = 'course-materials'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );

drop policy if exists "course materials uploader cleanup" on storage.objects;
create policy "course materials uploader cleanup"
  on storage.objects
  for delete
  to authenticated
  using (
    bucket_id = 'course-materials'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );
