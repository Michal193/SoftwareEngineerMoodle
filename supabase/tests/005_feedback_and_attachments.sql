-- Security / RLS test for task 161 (submission_feedback & feedback_attachments).
-- Run inside a transaction that rolls back so no test data persists.
begin;

-- Seed auth.users with raw_user_meta_data so create_signup_profile() satisfies NOT NULL columns.
insert into auth.users (id, email, raw_user_meta_data)
values
  (
    '11111111-1111-1111-1111-111111111111',
    'student1@example.test',
    '{"first_name":"Test","last_name":"StudentOne","national_id":"100000001"}'::jsonb
  ),
  (
    '22222222-2222-2222-2222-222222222222',
    'student2@example.test',
    '{"first_name":"Test","last_name":"StudentTwo","national_id":"100000002"}'::jsonb
  ),
  (
    '33333333-3333-3333-3333-333333333333',
    'lecturer@example.test',
    '{"first_name":"Test","last_name":"Lecturer","national_id":"100000003"}'::jsonb
  )
on conflict (id) do nothing;

-- Ensure profile roles/statuses match test expectations even if trigger already inserted the row.
insert into public.profiles (id, email, first_name, last_name, national_id, role, status)
values
  ('11111111-1111-1111-1111-111111111111', 'student1@example.test', 'Test', 'StudentOne', '100000001', 'student', 'active'),
  ('22222222-2222-2222-2222-222222222222', 'student2@example.test', 'Test', 'StudentTwo', '100000002', 'student', 'active'),
  ('33333333-3333-3333-3333-333333333333', 'lecturer@example.test', 'Test', 'Lecturer', '100000003', 'lecturer', 'active')
on conflict (id) do update
  set role = excluded.role,
      status = excluded.status;

insert into public.course_catalog (id, title)
values ('TEST-CS101', 'Test CS101')
on conflict (id) do nothing;

insert into public.course_memberships (course_id, user_id, role)
values
  ('TEST-CS101', '11111111-1111-1111-1111-111111111111', 'student'),
  ('TEST-CS101', '22222222-2222-2222-2222-222222222222', 'student'),
  ('TEST-CS101', '33333333-3333-3333-3333-333333333333', 'lecturer')
on conflict do nothing;

-- 1. Lecturer (staff) can insert feedback and an attachment for Student 1;
--    author_id and uploaded_by are set server-side from auth.uid().
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"33333333-3333-3333-3333-333333333333","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '33333333-3333-3333-3333-333333333333', true);

insert into public.submission_feedback (student_id, course_id, assignment_id, submission_id, source_type, body)
values ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'hw1', 'sub-1', 'lecturer', 'Great work on recursion.');

insert into public.feedback_attachments (feedback_id, file_name, storage_path, mime_type, size_bytes)
select id, 'notes.pdf', 'TEST-CS101/sub-1/notes.pdf', 'application/pdf', 2048
from public.submission_feedback
where submission_id = 'sub-1';

do $$
begin
  assert (
    select author_id = '33333333-3333-3333-3333-333333333333'::uuid
    from public.submission_feedback
    where submission_id = 'sub-1'
  ), 'author_id should be set server-side to lecturer';

  assert (
    select uploaded_by = '33333333-3333-3333-3333-333333333333'::uuid
    from public.feedback_attachments
    where file_name = 'notes.pdf'
  ), 'uploaded_by should be set server-side to lecturer';
end $$;

-- 1b. Lecturer cannot reassign student_id on UPDATE.
do $$
begin
  begin
    update public.submission_feedback
    set student_id = '22222222-2222-2222-2222-222222222222'
    where submission_id = 'sub-1';
    raise exception 'Updating student_id should have been blocked';
  exception when insufficient_privilege then
    null;
  end;
end $$;

-- 2. Student 1 can read her own feedback and attachment
select set_config('request.jwt.claims', '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '11111111-1111-1111-1111-111111111111', true);

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-1') = 1,
    'Student 1 should read own feedback';
  assert (select count(*) from public.feedback_attachments where file_name = 'notes.pdf') = 1,
    'Student 1 should read own attachment';
end $$;

-- 3. Student 2 cannot read Student 1's feedback or attachment
select set_config('request.jwt.claims', '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '22222222-2222-2222-2222-222222222222', true);

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-1') = 0,
    'Student 2 must NOT read Student 1 feedback';
  assert (select count(*) from public.feedback_attachments where file_name = 'notes.pdf') = 0,
    'Student 2 must NOT read Student 1 attachment';
end $$;

-- 4. Student 1 cannot insert feedback
select set_config('request.jwt.claims', '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '11111111-1111-1111-1111-111111111111', true);

do $$
begin
  begin
    insert into public.submission_feedback (student_id, course_id, assignment_id, submission_id, body)
    values ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'hw1', 'sub-fake', 'Self feedback');
    raise exception 'Student insert should have been blocked by RLS';
  exception when insufficient_privilege then
    null;
  end;
end $$;

-- 5. Privileged backend job inserts AI feedback, and Student 2 can read her own AI feedback without approval
reset role;
select set_config('request.jwt.claims', '', true);
select set_config('request.jwt.claim.sub', '', true);
set local role service_role;
set local row_security = off;

insert into public.submission_feedback (student_id, course_id, assignment_id, submission_id, source_type, body)
values ('22222222-2222-2222-2222-222222222222', 'TEST-CS101', 'hw1', 'sub-2', 'ai', 'AI generated insight.');

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-2') = 1,
    'service_role should write and read feedback';
end $$;

set local row_security = on;
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '22222222-2222-2222-2222-222222222222', true);

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-2' and source_type = 'ai') = 1,
    'Student 2 should read own AI feedback without lecturer approval';
end $$;

rollback;