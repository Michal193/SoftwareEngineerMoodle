-- Test of 202612270004_team1_service_availability.sql. Run it after the migration (SQL Editor or psql).
-- "team1 service availability test: PASSED" / no error -> everything passed. "FAIL ..." -> what broke.
-- Everything happens in one transaction that is rolled back: no data is changed.
-- Needs at least 2 rows in public.profiles.
-- To check that the migration is safe to re-run: run it twice, then run this test.
begin;

create function pg_temp.login(p_user uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_user, 'role', 'authenticated')::text, true),
         set_config('request.jwt.claim.sub', p_user::text, true);
$$;

-- Log in as the monitor's machine user (no row in public.profiles).
create function pg_temp.login_monitor() returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', gen_random_uuid(), 'role', 'authenticated',
           'app_metadata', json_build_object('machine_role', 'availability_monitor'))::text, true);
$$;

-- Runs a statement as the current role. True only when the database refuses it for lack of permission.
create function pg_temp.refused(p_sql text) returns boolean language plpgsql as $$
begin
  execute p_sql;
  return false;
exception when insufficient_privilege then return true;
end $$;

do $$
declare
  admin uuid;
  other uuid;
  d public.service_availability_daily;
  m public.service_availability_monthly;
  n int;
  stmt text;
  who text;
  failed boolean;
begin
  select id into admin from public.profiles order by id limit 1;
  select id into other from public.profiles where id <> admin order by id limit 1;
  if other is null then
    raise exception 'TEST SETUP: public.profiles needs at least 2 users';
  end if;
  update public.profiles set role = 'admin', status = 'active' where id = admin;
  update public.profiles set role = 'student', status = 'active' where id = other;
  delete from public.service_availability_daily; -- rolled back at the end

  perform pg_temp.login_monitor();

  -- 1: the monitor records a check; a second one in the same minute does not count
  set local role authenticated;
  perform public.record_service_checks('{"backend-core": true, "backend-ai": false}');
  perform public.record_service_checks('{"backend-core": false, "backend-ai": true}');
  reset role;
  select * into d from public.service_availability_daily where service = 'backend-core';
  if d.checks <> 1 or d.up_checks <> 1 or d.day <> (now() at time zone 'Asia/Jerusalem')::date then
    raise exception 'FAIL 1: wrong row for backend-core: %', d;
  end if;
  select * into d from public.service_availability_daily where service = 'backend-ai';
  if d.checks <> 1 or d.up_checks <> 0 then raise exception 'FAIL 1: wrong row for backend-ai: %', d; end if;

  -- 2: a check in a later minute is added to the same row
  update public.service_availability_daily set last_check_at = now() - interval '1 minute';
  set local role authenticated;
  perform public.record_service_checks('{"backend-core": false, "backend-ai": true}');
  reset role;
  select * into d from public.service_availability_daily where service = 'backend-core';
  if d.checks <> 2 or d.up_checks <> 1 then raise exception 'FAIL 2: the check was not added: %', d; end if;

  -- 3: unknown services and values that are not true / false are refused
  foreach stmt in array array['{"hacker": true}', '{"backend-core": "yes"}', '{"backend-core": 5}', '[true]', 'null'] loop
    failed := false;
    begin
      perform public.record_service_checks(stmt::jsonb);
    exception when check_violation or invalid_parameter_value then failed := true;
    end;
    if not failed then raise exception 'FAIL 3: accepted %', stmt; end if;
  end loop;

  -- 4: the monthly report. 30 days = 43200 minutes, 1% = 432 minutes = 7.2 hours
  delete from public.service_availability_daily;
  insert into public.service_availability_daily (service, day, checks, up_checks, last_check_at)
  select s.service, date '2026-11-01' + i, 1440, case when i = 0 then 1440 - s.down else 1440 end, now()
  from generate_series(0, 29) i, (values ('backend-core', 432), ('backend-ai', 433)) s (service, down);
  perform pg_temp.login(admin);
  set local role authenticated;
  select * into m from public.service_availability_monthly where service = 'backend-core';
  if m.month <> date '2026-11-01' or m.measured_minutes <> 43200 or m.downtime_minutes <> 432
     or m.availability_percent <> 99 or not m.meets_goal or m.measured_percent <> 100 then
    raise exception 'FAIL 4: wrong report: %', m;
  end if;
  select * into m from public.service_availability_monthly where service = 'backend-ai';
  if m.meets_goal then raise exception 'FAIL 4: 433 minutes of downtime must miss the goal: %', m; end if;
  reset role;

  -- 5: a student and a blocked admin see nothing
  update public.profiles set status = 'blocked' where id = admin;
  foreach who in array array[admin::text, other::text] loop
    perform pg_temp.login(who::uuid);
    set local role authenticated;
    select (select count(*) from public.service_availability_daily)
         + (select count(*) from public.service_availability_monthly) into n;
    reset role;
    if n <> 0 then raise exception 'FAIL 5: % can read the availability data', who; end if;
  end loop;

  -- 6: nobody writes directly or records checks: not anon, not a signed-in user (also not an admin,
  -- or someone who puts the claim in the metadata that users can edit), not service_role
  update public.profiles set status = 'active' where id = admin;
  foreach who in array array['anon', 'authenticated', 'service_role'] loop
    execute format('set local role %I', who);
    foreach stmt in array array[
      'insert into public.service_availability_daily values (''frontend'', current_date, 1, 1, now())',
      'update public.service_availability_daily set up_checks = checks',
      'delete from public.service_availability_daily'
    ] loop
      if not pg_temp.refused(stmt) then
        raise exception 'FAIL 6: % is allowed to: %', who, split_part(stmt, ' ', 1);
      end if;
    end loop;
    if who = 'anon' and not pg_temp.refused('select * from public.service_availability_monthly') then
      raise exception 'FAIL 6: anon can read the report';
    end if;
    reset role;
  end loop;

  foreach who in array array[
    '{"role": "anon"}',
    json_build_object('sub', other, 'role', 'authenticated')::text,
    json_build_object('sub', admin, 'role', 'authenticated')::text,
    json_build_object('sub', other, 'role', 'authenticated',
      'app_metadata', json_build_object('storage_role', 'course_materials_uploader'))::text,
    json_build_object('sub', other, 'role', 'authenticated',
      'user_metadata', json_build_object('machine_role', 'availability_monitor'))::text,
    '{"role": "service_role"}'
  ] loop
    perform set_config('request.jwt.claims', who, true);
    execute format('set local role %I', who::json ->> 'role');
    if not pg_temp.refused('select public.record_service_checks(''{"backend-core": true}'')') then
      raise exception 'FAIL 6: can record checks: %', who;
    end if;
    reset role;
  end loop;
  -- the monitor itself has no other access
  perform pg_temp.login_monitor();
  set local role authenticated;
  if not pg_temp.refused('delete from public.service_availability_daily') then
    raise exception 'FAIL 6: the monitor can delete';
  end if;
  select count(*) into n from public.service_availability_daily;
  reset role;
  if n <> 0 then raise exception 'FAIL 6: the monitor can read the data'; end if;

  -- 7: creating the monitor's user makes no profile; a normal signup still does
  insert into auth.users (id, email, raw_app_meta_data, raw_user_meta_data) values
    ('00000000-0000-4000-8000-0000000280a1', 'ab280-monitor@example.com',
     '{"machine_role": "availability_monitor"}', '{}'),
    ('00000000-0000-4000-8000-0000000280a2', 'ab280-student@example.com', '{}',
     '{"first_name": "Test", "last_name": "Student", "national_id": "280280280"}');
  if exists (select 1 from public.profiles where id = '00000000-0000-4000-8000-0000000280a1')
     or not exists (select 1 from public.profiles where id = '00000000-0000-4000-8000-0000000280a2') then
    raise exception 'FAIL 7: wrong profiles for new users';
  end if;

  raise notice 'team1 service availability test: PASSED';
end $$;

rollback;
