-- Test for 202612280002_admin_courses.sql (AB#246, AB#255).
-- Run in Supabase -> SQL Editor AFTER the migration. Everything is rolled back at the end.
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL" -> the message says which check failed.
do $$
declare
  admin uuid := gen_random_uuid();
  lect_a uuid := gen_random_uuid();
  lect_b uuid := gen_random_uuid();
  student uuid := gen_random_uuid();
  course text;
  n int;
  t record;
begin
  begin  -- undone by the final raise
    insert into auth.users (id, email, raw_user_meta_data) values
      (admin,   'test.admin.246@example.com',   '{"first_name":"Test","last_name":"Admin","national_id":"900000241"}'),
      (lect_a,  'test.lect.a.246@example.com',  '{"first_name":"Test","last_name":"LectA","national_id":"900000242"}'),
      (lect_b,  'test.lect.b.246@example.com',  '{"first_name":"Test","last_name":"LectB","national_id":"900000243"}'),
      (student, 'test.student.246@example.com', '{"first_name":"Test","last_name":"Student","national_id":"900000244"}');
    update public.profiles set role = 'admin' where id = admin;
    update public.profiles set role = 'lecturer' where id in (lect_a, lect_b);

    -- 1: a lecturer, a student and a deactivated admin are refused by every function
    update public.profiles set status = 'blocked' where id = admin;
    foreach course in array array[lect_a::text, student::text, admin::text] loop
      perform set_config('request.jwt.claims', json_build_object('sub', course, 'role', 'authenticated')::text, true);
      set local role authenticated;
      for t in select unnest(array['select * from public.admin_list_courses()',
          'select * from public.admin_list_active_lecturers()',
          format('select public.admin_save_course(null, ''x'', %L)', lect_a)]) as stmt loop
        begin
          execute t.stmt;
          raise exception 'FAIL 1: % was allowed for a user who is not an active admin', t.stmt;
        exception when insufficient_privilege then null;
        end;
      end loop;
      reset role;
    end loop;
    update public.profiles set status = 'active' where id = admin;

    perform set_config('request.jwt.claims', json_build_object('sub', admin, 'role', 'authenticated')::text, true);
    set local role authenticated;

    -- 2: create with an active lecturer
    course := public.admin_save_course(null, '  Test 246  ', lect_a);
    select * into t from public.admin_list_courses() c where c.id = course;
    if t.title <> 'Test 246' or jsonb_array_length(t.lecturers) <> 1
       or t.lecturers -> 0 ->> 'id' <> lect_a::text or not (t.lecturers -> 0 ->> 'active')::boolean then
      raise exception 'FAIL 2: wrong new course: %', t;
    end if;

    -- 3: replacing the lecturer leaves exactly the new one
    perform public.admin_save_course(course, 'Renamed', lect_b);
    select * into t from public.admin_list_courses() c where c.id = course;
    if t.title <> 'Renamed' or jsonb_array_length(t.lecturers) <> 1 or t.lecturers -> 0 ->> 'id' <> lect_b::text then
      raise exception 'FAIL 3: wrong updated course: %', t;
    end if;

    -- 4: an inactive lecturer stays listed in her course, leaves the picker, and blocks create and update
    reset role;
    update public.profiles set status = 'blocked' where id = lect_b;
    set local role authenticated;
    if exists (select 1 from public.admin_list_active_lecturers() l where l.id = lect_b) then
      raise exception 'FAIL 4: an inactive lecturer is offered for selection';
    end if;
    select * into t from public.admin_list_courses() c where c.id = course;
    if (t.lecturers -> 0 ->> 'active')::boolean then raise exception 'FAIL 4: she is shown as active'; end if;
    begin
      perform public.admin_save_course(null, 'New', lect_b);
      raise exception 'FAIL 4: a course was created with an inactive lecturer';
    exception when raise_exception then if sqlerrm <> 'LECTURER_INACTIVE' then raise; end if;
    end;
    begin
      perform public.admin_save_course(course, 'Changed', lect_b);
      raise exception 'FAIL 4: a course was updated with an inactive lecturer';
    exception when raise_exception then if sqlerrm <> 'LECTURER_INACTIVE' then raise; end if;
    end;
    select * into t from public.admin_list_courses() c where c.id = course;
    if t.title <> 'Renamed' then raise exception 'FAIL 4: a refused update changed the title'; end if;

    -- 5: a student, an unknown user, a blank title and an unknown course are refused
    for t in select * from (values (null::text, 'x', student, 'LECTURER_NOT_FOUND'),
        (null, 'x', gen_random_uuid(), 'LECTURER_NOT_FOUND'), (null, 'x', null, 'LECTURER_NOT_FOUND'),
        (null, '   ', lect_a, 'INVALID_TITLE'), ('no-such-course', 'x', lect_a, 'COURSE_NOT_FOUND')
      ) as v(cid, title, lect, expected) loop
      begin
        perform public.admin_save_course(t.cid, t.title, t.lect);
        raise exception 'FAIL 5: expected %', t.expected;
      exception when raise_exception then if sqlerrm <> t.expected then raise; end if;
      end;
    end loop;

    -- 6: several lecturers assigned by hand are never removed; a title change with one of them works
    reset role;
    update public.profiles set status = 'active' where id = lect_b;
    insert into public.course_memberships values (course, lect_a, 'lecturer'), (course, student, 'student');
    update public.profiles set role = 'lecturer' where id = student;
    set local role authenticated;
    begin
      perform public.admin_save_course(course, 'x', student);
      raise exception 'FAIL 6: one of several lecturers was replaced';
    exception when raise_exception then if sqlerrm <> 'MULTIPLE_LECTURERS' then raise; end if;
    end;
    perform public.admin_save_course(course, 'Two lecturers', lect_a);
    reset role;
    select count(*) into n from public.course_memberships m where m.course_id = course;
    if n <> 3 then raise exception 'FAIL 6: expected 3 members, saw %', n; end if;

    -- 7: the tables themselves stay closed for writing
    set local role authenticated;
    begin
      insert into public.course_catalog values ('direct-246', 'x');
      raise exception 'FAIL 7: a direct insert was allowed';
    exception when insufficient_privilege then null;
    end;
    reset role;
    raise exception 'ROLLBACK_OK';
  exception when others then
    if sqlerrm <> 'ROLLBACK_OK' then raise; end if;
  end;
end $$;
