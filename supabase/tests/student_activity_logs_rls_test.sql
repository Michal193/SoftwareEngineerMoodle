-- RLS test for public.student_activity_logs (Task #184).
-- Run in Supabase -> SQL Editor AFTER 008_student_activity_logs.sql.
-- Result: "Success. No rows returned" means all checks passed.
-- All test rows are rolled back.
--
-- Enrollment cannot be asserted until Team 1/2 provides an enrollment table
-- or authoritative verification helper; these checks cover student ownership
-- and the append-only student permissions.

do $$
declare
  owner_id uuid := gen_random_uuid();
  stranger_id uuid := gen_random_uuid();
  n int;
  ok boolean;
begin
  begin
    perform set_config('request.jwt.claims',
      json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
    set local role authenticated;

    insert into public.student_activity_logs
      (student_id, course_id, activity_type, metadata)
    values (owner_id::text, 'activity-rls-test', 'course_view', '{"test": true}'::jsonb);

    select count(*) into n from public.student_activity_logs
      where course_id = 'activity-rls-test';
    if n <> 1 then
      raise exception 'FAIL 1: the owner should see exactly 1 activity row, saw %', n;
    end if;

    ok := false;
    begin
      insert into public.student_activity_logs
        (student_id, course_id, activity_type)
      values (stranger_id::text, 'activity-rls-test', 'course_view');
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 2: a student was able to insert activity for another student';
    end if;

    ok := false;
    begin
      update public.student_activity_logs set course_id = 'changed'
        where course_id = 'activity-rls-test';
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 3: a student was able to update activity (% rows)', n;
    end if;

    ok := false;
    begin
      delete from public.student_activity_logs where course_id = 'activity-rls-test';
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 4: a student was able to delete activity (% rows)', n;
    end if;
    reset role;

    perform set_config('request.jwt.claims',
      json_build_object('sub', stranger_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    select count(*) into n from public.student_activity_logs
      where course_id = 'activity-rls-test';
    if n <> 0 then
      raise exception 'FAIL 5: another student must see nothing, saw % rows', n;
    end if;
    reset role;

    raise exception 'RLS_TESTS_PASSED';
  exception when others then
    if sqlerrm <> 'RLS_TESTS_PASSED' then
      raise;
    end if;
  end;
end $$;
