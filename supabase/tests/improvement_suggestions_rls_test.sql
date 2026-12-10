-- RLS test for public.improvement_suggestions (task 149 / US 85, acceptance criteria 5 and 6).
-- Run in Supabase -> SQL Editor AFTER 002_improvement_suggestions.sql.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed (the message says what was seen).
-- The test rows are always rolled back: nothing is left in the table.
--
-- Checks:
--   1. a student sees her own PUBLISHED suggestion
--   2. a student never sees her own UNPUBLISHED draft
--   3. another student sees nothing
--   4. the anon role sees nothing
--   5. a student cannot insert a suggestion
--   6. a student cannot update a suggestion (e.g. publish her own draft)
--   7. a student cannot delete a suggestion

do $$
declare
  owner_id uuid;
  stranger_id uuid := gen_random_uuid();
  n int;
  ok boolean;
begin
  select id into owner_id from public.profiles limit 1;
  if owner_id is null then
    raise exception 'TEST SETUP: public.profiles is empty, there is no user to attach test rows to';
  end if;

  begin  -- everything in this block is undone by the final raise
    insert into public.improvement_suggestions
      (user_id, assignment_id, submission_id, section, suggestion_text, is_published)
    values
      (owner_id, 'rls-test', 'sub-1', 'section A', 'published suggestion', true),
      (owner_id, 'rls-test', 'sub-1', 'section B', 'unpublished draft', false);

    -- 1 + 2: the owner (logged-in student)
    perform set_config('request.jwt.claims',
      json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
    set local role authenticated;

    select count(*) into n from public.improvement_suggestions
      where assignment_id = 'rls-test' and is_published;
    if n <> 1 then
      raise exception 'FAIL 1: the owner should see exactly 1 published suggestion, saw %', n;
    end if;

    select count(*) into n from public.improvement_suggestions
      where assignment_id = 'rls-test' and not is_published;
    if n <> 0 then
      raise exception 'FAIL 2: the owner must not see unpublished drafts, saw %', n;
    end if;

    -- 5, 6, 7: the owner still cannot write
    ok := false;
    begin
      insert into public.improvement_suggestions
        (user_id, assignment_id, submission_id, suggestion_text, is_published)
      values (owner_id, 'rls-test', 'sub-2', 'student-made suggestion', true);
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 5: a student was able to insert a suggestion';
    end if;

    ok := false;
    begin
      update public.improvement_suggestions set suggestion_text = 'changed'
        where assignment_id = 'rls-test';
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 6: a student was able to update a suggestion (% rows)', n;
    end if;

    ok := false;
    begin
      delete from public.improvement_suggestions where assignment_id = 'rls-test';
      get diagnostics n = row_count;
      if n = 0 then ok := true; end if;
    exception when insufficient_privilege then
      ok := true;
    end;
    if not ok then
      raise exception 'FAIL 7: a student was able to delete a suggestion (% rows)', n;
    end if;
    reset role;

    -- 3: another student
    perform set_config('request.jwt.claims',
      json_build_object('sub', stranger_id, 'role', 'authenticated')::text, true);
    set local role authenticated;
    select count(*) into n from public.improvement_suggestions where assignment_id = 'rls-test';
    if n <> 0 then
      raise exception 'FAIL 3: another student must see nothing, saw % rows', n;
    end if;
    reset role;

    -- 4: anon (no login)
    perform set_config('request.jwt.claims', json_build_object('role', 'anon')::text, true);
    set local role anon;
    begin
      select count(*) into n from public.improvement_suggestions where assignment_id = 'rls-test';
      if n <> 0 then
        raise exception 'FAIL 4: anon must see nothing, saw % rows', n;
      end if;
    exception when insufficient_privilege then
      null;  -- no privilege at all is also a pass
    end;
    reset role;

    raise exception 'RLS_TESTS_PASSED';  -- forces the rollback of the test rows
  exception when others then
    if sqlerrm <> 'RLS_TESTS_PASSED' then
      raise;  -- a real failure: show it
    end if;
  end;
end $$;
