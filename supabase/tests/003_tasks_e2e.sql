-- E2E DB/RLS flow check for Task 122 (public.tasks).
begin;

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '11111111-1111-1111-1111-111111111111', true);

insert into public.tasks (student_id, course_id, title, due_date, status)
values
  ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'HW 1', now() + interval '3 days', 'pending'),
  ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'HW 2', now() + interval '7 days', 'in_progress');

do $$
begin
  assert (
    select count(*) from public.tasks
    where student_id = '11111111-1111-1111-1111-111111111111'
      and status in ('pending', 'in_progress')
  ) = 2, 'Student 1 should see 2 active tasks';
end $$;

update public.tasks
set status = 'completed'
where student_id = '11111111-1111-1111-1111-111111111111'
  and title = 'HW 1';

do $$
begin
  assert (
    select count(*) from public.tasks
    where student_id = '11111111-1111-1111-1111-111111111111'
      and status <> 'completed'
  ) = 1, 'Active list should drop to 1 after completing HW 1';

  assert (
    select count(*) from public.tasks
    where student_id = '11111111-1111-1111-1111-111111111111'
      and status = 'completed'
  ) = 1, 'Completed list should include HW 1';
end $$;

select set_config('request.jwt.claims', '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}', true);
select set_config('request.jwt.claim.sub', '22222222-2222-2222-2222-222222222222', true);

update public.tasks
set status = 'pending'
where student_id = '11111111-1111-1111-1111-111111111111'
  and title = 'HW 1';

do $$
begin
  assert (
    select count(*) from public.tasks
    where student_id = '11111111-1111-1111-1111-111111111111'
  ) = 0, 'Student 2 must not see Student 1 tasks';
end $$;

rollback;