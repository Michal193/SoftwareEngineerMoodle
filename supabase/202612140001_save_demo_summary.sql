-- The function only saves public demonstration material in the caller's own list.
-- Real course material needs the separate, enrollment-aware Courses integration.
begin;

create or replace function public.store_own_summary(
  owner_id uuid, p_id uuid, p_course_id text, p_material_id text, source_course text,
  source_material text, p_summary text, p_detail_level text
) returns uuid language plpgsql set search_path = '' as $$
begin
  insert into public.saved_summaries
    (id, user_id, course_id, material_id, course_name, material_name, summary, detail_level)
  values (p_id, owner_id, p_course_id, p_material_id, source_course, source_material, p_summary, p_detail_level)
  on conflict (id) do nothing;

  if not exists (
    select 1 from public.saved_summaries
    where id = p_id and user_id = owner_id and course_id = p_course_id
      and material_id = p_material_id and summary = p_summary and detail_level = p_detail_level
  ) then
    raise exception using errcode = '23505', message = 'Summary could not be saved';
  end if;

  return p_id;
end;
$$;
revoke execute on function public.store_own_summary(uuid, uuid, text, text, text, text, text, text)
  from public, anon, authenticated;

create or replace function public.save_demo_summary(
  p_id uuid, p_course_id text, p_material_id text, p_summary text, p_detail_level text
) returns uuid language plpgsql security definer set search_path = '' as $$
declare
  owner_id uuid := auth.uid();
  source_course text;
  source_material text;
begin
  if owner_id is null then
    raise exception using errcode = '42501', message = 'Authentication required';
  end if;

  select demo.course_name, demo.material_name
    into source_course, source_material
  from (values
    ('1', '101', 'הנדסת תוכנה', 'מבוא להנדסת תוכנה'),
    ('1', '102', 'הנדסת תוכנה', 'מודל Agile'),
    ('2', '201', 'בסיסי נתונים', 'מבוא ל-SQL')
  ) as demo(course_id, material_id, course_name, material_name)
  where demo.course_id = p_course_id and demo.material_id = p_material_id;

  if not found then
    raise exception using errcode = '22023', message = 'Unknown demonstration material';
  end if;

  return public.store_own_summary(owner_id, p_id, p_course_id, p_material_id,
    source_course, source_material, p_summary, p_detail_level);
end;
$$;

revoke execute on function public.save_demo_summary(uuid, text, text, text, text)
  from public, anon;
grant execute on function public.save_demo_summary(uuid, text, text, text, text)
  to authenticated;

commit;
