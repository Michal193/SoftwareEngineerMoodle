-- Run on a local Supabase instance after the migration, with two test Auth users.
begin;

do $$
declare
  users uuid[];
  summary_a uuid := gen_random_uuid();
  summary_b uuid := gen_random_uuid();
begin
  select array(select id from auth.users order by id limit 2) into users;
  if cardinality(users) <> 2 then
    raise exception 'Create two local Auth test users before running this test';
  end if;

  insert into public.saved_summaries
    (id, user_id, course_id, material_id, course_name, material_name, summary, detail_level)
  values
    (summary_a, users[1], 'c', 'm', 'Course', 'Material', 'A summary', 'short'),
    (summary_b, users[2], 'c', 'm', 'Course', 'Material', 'B summary', 'detailed');

  for i in 1..2 loop
    perform set_config('request.jwt.claims',
      json_build_object('sub', users[i], 'role', 'authenticated')::text, true);
    set local role authenticated;
    if (select count(*) from public.saved_summaries where id in (summary_a, summary_b)) <> 1
       or not exists (select from public.saved_summaries
                      where id = case i when 1 then summary_a else summary_b end) then
      raise exception 'Authenticated user must see only their own test row';
    end if;
    begin
      insert into public.saved_summaries
        (user_id, course_id, material_id, course_name, material_name, summary, detail_level)
      values (users[i], 'c', 'm', 'Course', 'Material', 'Direct insert', 'short');
      raise exception 'Authenticated user was able to insert directly';
    exception when insufficient_privilege then
      null;
    end;
    reset role;
  end loop;

  perform set_config('request.jwt.claims', '{"role":"anon"}', true);
  set local role anon;
  begin
    perform id from public.saved_summaries where id = summary_a;
    raise exception 'Anonymous role has read privileges';
  exception when insufficient_privilege then
    null;
  end;
  reset role;
end $$;

rollback;
