-- E2E DB/RLS flow check for Task 122 (public.tasks).
begin;

set local role authenticated;

do $$
declare
  v_hw1_id bigint;
  v_hw2_id bigint;
  v_count integer;
  v_updated_count integer;
  v_status text;
begin
  -- Act as Student 1
  perform set_config('request.jwt.claims', '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}', true);
  perform set_config('request.jwt.claim.sub', '11111111-1111-1111-1111-111111111111', true);

  insert into public.tasks (student_id, course_id, title, due_date, status)
  values ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'HW 1', now() + interval '3 days', 'pending')
  returning id into v_hw1_id;

  insert into public.tasks (student_id, course_id, title, due_date, status)
  values ('11111111-1111-1111-1111-111111111111', 'TEST-CS101', 'HW 2', now() + interval '7 days', 'in_progress')
  returning id into v_hw2_id;

  -- Check Student 1 sees both newly inserted active tasks
  select count(*) into v_count
  from public.tasks
  where id in (v_hw1_id, v_hw2_id)
    and student_id = '11111111-1111-1111-1111-111111111111'
    and status in ('pending', 'in_progress');

  assert v_count = 2, format('Student 1 should see 2 active tasks, got %s', v_count);

  -- Mark HW 1 as completed
  update public.tasks
  set status = 'completed'
  where id = v_hw1_id
    and student_id = '11111111-1111-1111-1111-111111111111';

  get diagnostics v_updated_count = row_count;
  assert v_updated_count = 1, format('Expected Student 1 UPDATE to affect 1 row, got %s', v_updated_count);

  -- Check active drops to 1 and completed includes HW 1
  select count(*) into v_count
  from public.tasks
  where id in (v_hw1_id, v_hw2_id)
    and student_id = '11111111-1111-1111-1111-111111111111'
    and status <> 'completed';

  assert v_count = 1, format('Active list should drop to 1 after completing HW 1, got %s', v_count);

  select count(*) into v_count
  from public.tasks
  where id = v_hw1_id
    and student_id = '11111111-1111-1111-1111-111111111111'
    and status = 'completed';

  assert v_count = 1, format('Completed list should include HW 1, got %s', v_count);

  -- Switch to Student 2 and verify cross-student UPDATE affects 0 rows
  perform set_config('request.jwt.claims', '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}', true);
  perform set_config('request.jwt.claim.sub', '22222222-2222-2222-2222-222222222222', true);

  update public.tasks
  set status = 'pending'
  where id = v_hw1_id;

  get diagnostics v_updated_count = row_count;
  assert v_updated_count = 0, format('Expected cross-student UPDATE to affect 0 rows, got %s', v_updated_count);

  -- Read-isolation check for Student 2
  select count(*) into v_count
  from public.tasks
  where id in (v_hw1_id, v_hw2_id)
    and student_id = '11111111-1111-1111-1111-111111111111';

  assert v_count = 0, format('Student 2 must not see Student 1 tasks, got %s', v_count);

  -- Switch back to Student 1 and confirm HW 1 is still completed
  perform set_config('request.jwt.claims', '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}', true);
  perform set_config('request.jwt.claim.sub', '11111111-1111-1111-1111-111111111111', true);

  select status into v_status
  from public.tasks
  where id = v_hw1_id
    and student_id = '11111111-1111-1111-1111-111111111111';

  assert v_status = 'completed', format('Expected HW 1 to remain completed, got %s', coalesce(v_status, '<missing>'));
end $$;

rollback;