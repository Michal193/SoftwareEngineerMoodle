-- US 58 / AB#58: students submit assignments. Safe to re-run.
-- DEPENDS ON 007_team1_assignments.sql, 008_team1_submissions.sql (creates the table and the
-- bucket) and 202612200001_team1_submissions_access.sql (who may read). Run them first.
begin;

alter table public.submissions
  add column if not exists file_size_bytes bigint,
  add column if not exists content_type text,
  add column if not exists updated_at timestamptz not null default now(),
  add column if not exists status text not null default 'submitted';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.submissions'::regclass
      and conname = 'submissions_one_per_student_assignment'
  ) then
    alter table public.submissions
      add constraint submissions_one_per_student_assignment
      unique (student_id, course_id, assignment_id);
  end if;
end;
$$;

create index if not exists submissions_student_assignment_idx
  on public.submissions (student_id, course_id, assignment_id, submitted_at desc);
create index if not exists submissions_course_assignment_idx
  on public.submissions (course_id, assignment_id);

alter table public.submissions enable row level security;
revoke all on table public.submissions from public, anon, authenticated;
grant select on table public.submissions to authenticated;
grant insert, update on table public.submissions to service_role;

drop policy if exists submissions_service_insert on public.submissions;
create policy submissions_service_insert
  on public.submissions for insert to service_role
  with check (auth.role() = 'service_role');

drop policy if exists submissions_service_update on public.submissions;
create policy submissions_service_update
  on public.submissions for update to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');

-- A small authenticated RPC lets the courses backend insert through the anon
-- key without granting direct table writes or configuring a service-role key.
create or replace function public.create_assignment_submission(
  p_id text,
  p_course_id text,
  p_assignment_id text,
  p_student_id text,
  p_file_name text,
  p_storage_path text,
  p_file_size_bytes bigint,
  p_content_type text
)
returns public.submissions
language plpgsql
security definer
set search_path = pg_catalog, public, auth
as $$
declare
  created_submission public.submissions;
  assignment_due_date timestamptz;
  has_enrollment boolean;
  expected_storage_prefix text;
  storage_file_size text;
  storage_content_type text;
  verified_file_size_bytes bigint;
begin
  if auth.uid() is null or auth.uid()::text <> p_student_id then
    raise exception 'Submission student does not match the authenticated user'
      using errcode = '42501';
  end if;

  if to_regclass('public.assignments') is null then
    raise exception 'Assignments schema is not available'
      using errcode = '55000';
  end if;

  if to_regclass('public.course_memberships') is null then
    raise exception 'Course memberships schema is not available'
      using errcode = '55000';
  end if;

  execute
    'select due_date from public.assignments
     where id = $1 and course_id = $2'
    into assignment_due_date
    using p_assignment_id, p_course_id;
  if assignment_due_date is null then
    raise exception 'Assignment does not belong to this course'
      using errcode = '23503';
  end if;

  execute
    'select exists (
       select 1 from public.course_memberships
       where course_id = $1 and user_id = auth.uid() and role = ''student''
     )'
    into has_enrollment
    using p_course_id;
  if not has_enrollment then
    raise exception 'Student is not enrolled in this course'
      using errcode = '42501';
  end if;

  -- The database clock decides. backend-courses recognizes this message.
  if now() > assignment_due_date then
    raise exception 'The assignment due date has passed'
      using errcode = 'P0001';
  end if;

  expected_storage_prefix :=
    p_course_id || '/' || p_assignment_id || '/' || p_student_id || '/';
  if left(p_storage_path, length(expected_storage_prefix)) <> expected_storage_prefix then
    raise exception 'Uploaded object does not match the submission'
      using errcode = '42501';
  end if;

  select metadata ->> 'size', metadata ->> 'mimetype'
    into storage_file_size, storage_content_type
  from storage.objects
  where bucket_id = 'submissions'
    and name = p_storage_path;
  if not found
    or storage_file_size is null
    or storage_file_size !~ '^[0-9]+$'
    or storage_content_type is null
    or storage_content_type = ''
  then
    raise exception 'Uploaded object metadata is unavailable'
      using errcode = '22023';
  end if;

  verified_file_size_bytes := storage_file_size::bigint;
  if verified_file_size_bytes is distinct from p_file_size_bytes
    or storage_content_type is distinct from p_content_type
  then
    raise exception 'Submission metadata does not match the uploaded object'
      using errcode = '22023';
  end if;

  insert into public.submissions (
    id, course_id, assignment_id, student_id, file_name,
    storage_path, file_size_bytes, content_type, student_name
  )
  values (
    p_id, p_course_id, p_assignment_id, p_student_id, p_file_name,
    p_storage_path, verified_file_size_bytes, storage_content_type,
    (select first_name || ' ' || last_name from public.profiles where id = auth.uid())
  )
  on conflict on constraint submissions_one_per_student_assignment do nothing
  returning * into created_submission;

  if not found then
    raise exception 'Student already submitted this assignment'
      using errcode = '23505';
  end if;

  return created_submission;
end;
$$;

revoke all on function public.create_assignment_submission(
  text, text, text, text, text, text, bigint, text
) from public, anon;
grant execute on function public.create_assignment_submission(
  text, text, text, text, text, text, bigint, text
) to authenticated;

insert into storage.buckets (
  id, name, public, file_size_limit, allowed_mime_types
)
values (
  'submissions',
  'submissions',
  false,
  5242880,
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

drop policy if exists "assignment submissions uploader insert" on storage.objects;
create policy "assignment submissions uploader insert"
  on storage.objects
  for insert
  to authenticated
  with check (
    bucket_id = 'submissions'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );

-- Supabase Storage deletes only files that the user can also read (cleanup after a failed save).
drop policy if exists "assignment submissions uploader read" on storage.objects;
create policy "assignment submissions uploader read"
  on storage.objects
  for select
  to authenticated
  using (
    bucket_id = 'submissions'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );

drop policy if exists "assignment submissions uploader cleanup" on storage.objects;
create policy "assignment submissions uploader cleanup"
  on storage.objects
  for delete
  to authenticated
  using (
    bucket_id = 'submissions'
    and (auth.jwt() -> 'app_metadata' ->> 'storage_role') = 'course_materials_uploader'
  );

commit;
