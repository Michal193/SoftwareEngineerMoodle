-- Security / RLS test for task 161 (submission_feedback & feedback_attachments).
-- Run inside a transaction that rolls back so no test data persists.
begin;

-- Seed test users (replace/match profiles schema columns if your local DB adds required fields)
insert into public.profiles (id, role, status)
values
  ('11111111-1111-1111-1111-111111111111', 'student', 'active'),
  ('22222222-2222-2222-2222-222222222222', 'student', 'active'),
  ('33333333-3333-3333-3333-333333333333', 'lecturer', 'active')
on conflict (id) do nothing;

insert into public.course_catalog (id)
values ('TEST-CS101')
on conflict (id) do nothing;

insert into public.course_memberships (course_id, user_id, role)
values
  ('TEST-CS101', '11111111-1111-1111-1111-111111111111', 'student'),
  ('TEST-CS101', '22222222-2222-2222-2222-222222222222', 'student'),
  ('TEST-CS101', '33333333-3333-3333-3333-333333333333', 'lecturer')
on conflict do nothing;

-- 1. Lecturer (staff) can insert feedback and an attachment for Student 1
set local role authenticated;
set local "request.jwt.claims" = '{"sub":"33333333-3333-3333-3333-333333333333","role":"authenticated"}';

insert into public.submission_feedback (student_id, course_id, assignment_id, submission_id, source_type, body)
values ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'hw1', 'sub-1', 'lecturer', 'Great work on recursion.');

insert into public.feedback_attachments (feedback_id, file_name, storage_path, mime_type, size_bytes)
select id, 'notes.pdf', 'TEST-CS101/sub-1/notes.pdf', 'application/pdf', 2048
from public.submission_feedback
where submission_id = 'sub-1';

-- 2. Student 1 can read her own feedback and attachment
set local "request.jwt.claims" = '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}';

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-1') = 1,
    'Student 1 should read own feedback';
  assert (select count(*) from public.feedback_attachments where file_name = 'notes.pdf') = 1,
    'Student 1 should read own attachment';
end $$;

-- 3. Student 2 cannot read Student 1's feedback or attachment
set local "request.jwt.claims" = '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}';

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-1') = 0,
    'Student 2 must NOT read Student 1 feedback';
  assert (select count(*) from public.feedback_attachments where file_name = 'notes.pdf') = 0,
    'Student 2 must NOT read Student 1 attachment';
end $$;

-- 4. Student 1 cannot insert feedback
set local "request.jwt.claims" = '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}';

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

-- 5. service_role can insert/read/delete
reset role;
set local role service_role;

insert into public.submission_feedback (student_id, course_id, assignment_id, submission_id, source_type, body)
values ('22222222-2222-2222-2222-222222222222', 'TEST-CS101', 'hw1', 'sub-2', 'ai', 'AI generated insight.');

do $$
begin
  assert (select count(*) from public.submission_feedback where submission_id = 'sub-2') = 1,
    'service_role should write and read feedback';
end $$;

rollback;