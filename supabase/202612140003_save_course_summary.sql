-- Requires the Materials table from the Courses service and the course membership migration.
begin;

create or replace function public.save_course_summary(
  p_id uuid, p_course_id text, p_material_id text, p_summary text, p_detail_level text
) returns uuid language plpgsql security definer set search_path = '' as $$
declare
  owner_id uuid := auth.uid();
  source_course text;
  source_material text;
begin
  select c.title, m.title into source_course, source_material
  from public.course_catalog c
  join public.course_memberships e on e.course_id = c.id
  join public.profiles p on p.id = e.user_id
  join public.materials m on m.course_id = c.id
  where e.user_id = owner_id and e.role = 'student' and p.status = 'active'
    and c.id = p_course_id and m.id = p_material_id;

  if not found then
    raise exception using errcode = '42501', message = 'Course material unavailable';
  end if;
  return public.store_own_summary(owner_id, p_id, p_course_id, p_material_id,
    source_course, source_material, p_summary, p_detail_level);
end;
$$;

revoke execute on function public.save_course_summary(uuid, text, text, text, text)
  from public, anon;
grant execute on function public.save_course_summary(uuid, text, text, text, text)
  to authenticated;

commit;
