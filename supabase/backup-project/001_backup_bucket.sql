-- Backup project ONLY (AB#210, Story 111). Do NOT run this in the app's Supabase project
-- or in the test project. Run it in the SQL Editor of the separate project for backups.
--
-- Before running it, in the backup project (Dashboard):
--   1. Authentication -> Sign In / Providers: turn OFF "Allow new users to sign up",
--      so nobody else can get a user in this project.
--   2. Authentication -> Users -> Add user: create the user backup-writer
--      (email + a strong password). Put them only in the server's environment
--      (BACKUP_WRITER_EMAIL / BACKUP_WRITER_PASSWORD), never in Git.
--   3. Copy the user's id (UUID) and paste it below instead of the placeholder.
--
-- What this file does:
--   * a PRIVATE bucket "backups" (no public links)
--   * one policy: backup-writer may only INSERT (upload new files) into that bucket.
--     There is no SELECT, UPDATE or DELETE policy, so she cannot list, read, overwrite
--     or delete backups. Reading and cleanup are done by the project owner in the Dashboard.
-- Safe to re-run.

insert into storage.buckets (id, name, public)
values ('backups', 'backups', false)
on conflict (id) do update set public = false;

drop policy if exists backups_writer_insert_only on storage.objects;
create policy backups_writer_insert_only on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'backups'
    and (select auth.uid()) = 'REPLACE-WITH-BACKUP-WRITER-USER-ID'::uuid
  );
