-- Task 156 (US 85): saving suggestions in public.improvement_suggestions.
-- Run in Supabase -> SQL Editor AFTER 002_improvement_suggestions.sql.
--
-- Result:
--   * "Success. No rows returned" -> every check passed.
--   * a red error starting with "FAIL" -> the message says which check failed.
-- Needs at least 1 row in public.profiles. Everything is rolled back.
--
-- Checks: the backend (service_role) can save a draft and publish it, Hebrew text
-- is kept as is, a new row is not published by default, invalid rows are refused,
-- and the student sees the suggestion only after it is published.
begin;

do $$
declare
  owner_id uuid;
  saved public.improvement_suggestions;
  n int;
  content constant text := E'הבעיה: חסרה דוגמה\nהצעה: להוסיף דוגמה';
begin
  select id into owner_id from public.profiles limit 1;
  if owner_id is null then
    raise exception 'TEST SETUP: public.profiles is empty';
  end if;

  perform set_config('request.jwt.claims', json_build_object('role', 'service_role')::text, true);
  set local role service_role;

  insert into public.improvement_suggestions
    (user_id, assignment_id, submission_id, section, suggestion_text)
  values (owner_id, 'qa-156', 'qa-156-sub', 'הנמקה', content)
  returning * into saved;

  if saved.suggestion_text <> content or saved.section <> 'הנמקה' then
    raise exception 'FAIL: the saved text differs from the sent text';
  end if;
  if saved.is_published or saved.created_at is null then
    raise exception 'FAIL: a new suggestion must be an unpublished draft with a creation date';
  end if;

  begin
    insert into public.improvement_suggestions (user_id, assignment_id, submission_id, suggestion_text)
    values (owner_id, 'qa-156', 'qa-156-sub', '   ');
    raise exception 'FAIL: a blank suggestion was saved';
  exception when check_violation then null;
  end;

  begin
    insert into public.improvement_suggestions (user_id, submission_id, suggestion_text)
    values (owner_id, 'qa-156-sub', 'x');
    raise exception 'FAIL: a suggestion without assignment_id was saved';
  exception when not_null_violation then null;
  end;

  begin
    insert into public.improvement_suggestions (user_id, assignment_id, submission_id, suggestion_text)
    values (gen_random_uuid(), 'qa-156', 'qa-156-sub', 'x');
    raise exception 'FAIL: a suggestion of an unknown user was saved';
  exception when foreign_key_violation then null;
  end;

  reset role;
  perform set_config('request.jwt.claims',
    json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
  set local role authenticated;
  select count(*) into n from public.improvement_suggestions where assignment_id = 'qa-156';
  if n <> 0 then
    raise exception 'FAIL: the student sees a draft';
  end if;

  reset role;
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role')::text, true);
  set local role service_role;
  update public.improvement_suggestions set is_published = true where id = saved.id;

  reset role;
  perform set_config('request.jwt.claims',
    json_build_object('sub', owner_id, 'role', 'authenticated')::text, true);
  set local role authenticated;
  select count(*) into n from public.improvement_suggestions
    where assignment_id = 'qa-156' and suggestion_text = content;
  if n <> 1 then
    raise exception 'FAIL: the student does not see her published suggestion';
  end if;

  reset role;
end $$;

rollback;
