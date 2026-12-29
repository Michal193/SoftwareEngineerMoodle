begin;

-- Backup reader is a machine account, not an LMS user.
-- Preserve the existing availability monitor exception.
-- Do not modify Core's profile creation function.

drop trigger if exists on_auth_user_created_profile
  on auth.users;

create trigger on_auth_user_created_profile
  after insert on auth.users
  for each row
  when (
    (new.raw_app_meta_data ->> 'machine_role')
      is distinct from 'availability_monitor'
    and
    (new.raw_app_meta_data ->> 'machine_role')
      is distinct from 'backup_reader'
  )
  execute function public.create_signup_profile();


-- Allow the backup reader to read only the required buckets.
create policy backup_reader_select
on storage.objects
for select to authenticated
using (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role') = 'backup_reader'
  and bucket_id in ('course-materials', 'submissions')
);

-- Prevent access to other buckets through existing or future policies.
create policy backup_reader_select_guard
on storage.objects as restrictive
for select to authenticated
using (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
  or bucket_id in ('course-materials', 'submissions')
);

-- Explicitly prevent all Storage write operations.
create policy backup_reader_no_insert
on storage.objects as restrictive
for insert to authenticated
with check (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
);

create policy backup_reader_no_update
on storage.objects as restrictive
for update to authenticated
using (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
)
with check (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
);

create policy backup_reader_no_delete
on storage.objects as restrictive
for delete to authenticated
using (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
);


-- Prevent the backup reader from accessing infrastructure checks.
create policy backup_reader_no_infra_access
on public.infra_checks as restrictive
for all to authenticated
using (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
)
with check (
  (auth.jwt() -> 'app_metadata' ->> 'machine_role')
    is distinct from 'backup_reader'
);

commit;
