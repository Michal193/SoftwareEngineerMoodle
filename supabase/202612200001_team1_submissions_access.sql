-- US #60: allow active course staff to read course submissions, and students
-- to read only their own submission files.
-- Depends on 004_profiles.sql and 202612140002_course_memberships.sql.
-- Safe to re-run.

drop policy if exists "submissions select lecturer course" on public.submissions;
create policy "submissions select lecturer course"
  on public.submissions for select to authenticated
  using (
    exists (
      select 1
      from public.course_memberships m
      join public.profiles p on p.id = m.user_id
      where m.course_id = submissions.course_id
        and m.user_id = (select auth.uid())
        and m.role in ('lecturer', 'teaching_assistant')
        and p.role in ('lecturer', 'teaching_assistant')
        and p.status = 'active'
    )
    or (
      submissions.student_id = (select auth.uid())::text
      and exists (
        select 1
        from public.course_memberships m
        join public.profiles p on p.id = m.user_id
        where m.course_id = submissions.course_id
          and m.user_id = (select auth.uid())
          and m.role = 'student'
          and p.role = 'student'
          and p.status = 'active'
      )
    )
  );

drop policy if exists "submission files staff read" on storage.objects;
create policy "submission files staff read"
  on storage.objects
  for select
  to authenticated
  using (
    bucket_id = 'submissions'
    and (
      exists (
        select 1
        from public.submissions s
        join public.course_memberships m
          on m.course_id = s.course_id
          and m.user_id = (select auth.uid())
          and m.role in ('lecturer', 'teaching_assistant')
        join public.profiles p
          on p.id = m.user_id
          and p.role in ('lecturer', 'teaching_assistant')
          and p.status = 'active'
        where s.course_id = split_part(storage.objects.name, '/', 1)
          and s.storage_path = storage.objects.name
      )
      or exists (
        select 1
        from public.submissions s
        join public.course_memberships m
          on m.course_id = s.course_id
          and m.user_id = (select auth.uid())
          and m.role = 'student'
        join public.profiles p
          on p.id = m.user_id
          and p.role = 'student'
          and p.status = 'active'
        where s.course_id = split_part(storage.objects.name, '/', 1)
          and s.storage_path = storage.objects.name
          and s.student_id = (select auth.uid())::text
      )
    )
  );
