-- AB#246, AB#255 (US 108): an admin creates / updates a course and assigns its lecturer.
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql and 202612140002_course_memberships.sql.
-- Safe to re-run. Adds functions only: no table, policy or existing row is changed.
--
-- Why functions and not table grants: course_catalog and course_memberships stay read-only
-- for everyone. Each function first checks that the caller is an ACTIVE admin.
-- save_course checks the lecturer and saves in one transaction, holding a lock on her profile:
-- she cannot be deactivated between the check and the save, and nothing is saved halfway.
--
-- Errors: 42501 = not an active admin. Otherwise the message is a fixed code:
--   INVALID_TITLE, COURSE_NOT_FOUND, LECTURER_NOT_FOUND, LECTURER_INACTIVE, MULTIPLE_LECTURERS
begin;

create or replace function public.require_active_admin()
returns void language plpgsql security definer set search_path = '' as $$
begin
  if not exists (
    select 1 from public.profiles p
    where p.id = auth.uid() and p.role = 'admin' and p.status = 'active'
  ) then
    raise exception using errcode = '42501', message = 'Active admin required';
  end if;
end;
$$;

-- The lecturers that may be chosen for a course: active only.
create or replace function public.admin_list_active_lecturers()
returns table (id uuid, name text, email text)
language plpgsql security definer set search_path = '' as $$
begin
  perform public.require_active_admin();
  return query
    select p.id, p.first_name || ' ' || p.last_name, p.email
    from public.profiles p
    where p.role = 'lecturer' and p.status = 'active'
    order by p.last_name, p.first_name, p.id;
end;
$$;

-- All courses with their lecturers. An inactive lecturer is still listed, with active = false.
create or replace function public.admin_list_courses()
returns table (id text, title text, lecturers jsonb)
language plpgsql security definer set search_path = '' as $$
begin
  perform public.require_active_admin();
  return query
    select c.id, c.title, coalesce(
      jsonb_agg(jsonb_build_object('id', p.id, 'name', p.first_name || ' ' || p.last_name,
                                   'active', p.status = 'active') order by p.last_name, p.id)
        filter (where p.id is not null), '[]'::jsonb)
    from public.course_catalog c
    left join public.course_memberships m on m.course_id = c.id and m.role = 'lecturer'
    left join public.profiles p on p.id = m.user_id
    group by c.id, c.title
    order by c.title, c.id;
end;
$$;

-- p_course_id null = create. Returns the course id.
create or replace function public.admin_save_course(p_course_id text, p_title text, p_lecturer_id uuid)
returns text language plpgsql security definer set search_path = '' as $$
declare
  saved_id text := p_course_id;
  new_title text := btrim(coalesce(p_title, ''));
  lecturer public.profiles;
  others int;
begin
  perform public.require_active_admin();
  if length(new_title) not between 1 and 200 then
    raise exception 'INVALID_TITLE';
  end if;
  if p_course_id is not null then
    perform 1 from public.course_catalog c where c.id = p_course_id for update;
    if not found then raise exception 'COURSE_NOT_FOUND'; end if;
  end if;

  select * into lecturer from public.profiles p where p.id = p_lecturer_id for share;
  if not found or lecturer.role <> 'lecturer' then
    raise exception 'LECTURER_NOT_FOUND';
  end if;
  if lecturer.status <> 'active' then
    raise exception 'LECTURER_INACTIVE';
  end if;

  if p_course_id is null then
    saved_id := gen_random_uuid()::text;
    insert into public.course_catalog (id, title) values (saved_id, new_title);
  else
    update public.course_catalog c set title = new_title where c.id = saved_id;
  end if;

  if not exists (select 1 from public.course_memberships m
                 where m.course_id = saved_id and m.user_id = p_lecturer_id and m.role = 'lecturer') then
    -- One lecturer is replaced. Several lecturers were assigned by hand: do not guess whom to remove.
    select count(*) into others from public.course_memberships m
      where m.course_id = saved_id and m.role = 'lecturer';
    if others > 1 then raise exception 'MULTIPLE_LECTURERS'; end if;
    delete from public.course_memberships m where m.course_id = saved_id and m.role = 'lecturer';
    insert into public.course_memberships (course_id, user_id, role)
      values (saved_id, p_lecturer_id, 'lecturer')
      on conflict (course_id, user_id) do update set role = 'lecturer';
  end if;
  return saved_id;
end;
$$;

revoke execute on function public.require_active_admin() from public, anon, authenticated;
revoke execute on function public.admin_list_active_lecturers() from public, anon;
revoke execute on function public.admin_list_courses() from public, anon;
revoke execute on function public.admin_save_course(text, text, uuid) from public, anon;
grant execute on function public.admin_list_active_lecturers() to authenticated;
grant execute on function public.admin_list_courses() to authenticated;
grant execute on function public.admin_save_course(text, text, uuid) to authenticated;

commit;
