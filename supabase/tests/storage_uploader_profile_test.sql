-- Local isolated database only. The test fixture never grants Storage access.
begin;

do $$
declare
  ordinary_id uuid := gen_random_uuid();
  uploader_id uuid := gen_random_uuid();
  claimed_id uuid := gen_random_uuid();
begin
  insert into auth.users (id, email, raw_user_meta_data, raw_app_meta_data) values
    (ordinary_id, ordinary_id || '@example.test',
      '{"first_name":"Synthetic","last_name":"Student","national_id":"000000001"}', '{}'),
    (uploader_id, uploader_id || '@example.test',
      '{}', '{"storage_role":"course_materials_uploader"}');

  if not exists (select 1 from public.profiles where id = ordinary_id and role = 'student') then
    raise exception 'A regular signup must create the student profile';
  end if;
  if exists (select 1 from public.profiles where id = uploader_id) then
    raise exception 'The technical uploader must not receive an application profile';
  end if;

  begin
    insert into auth.users (id, email, raw_user_meta_data, raw_app_meta_data) values
      (claimed_id, claimed_id || '@example.test',
        '{"storage_role":"course_materials_uploader"}', '{}');
    raise exception 'User-editable metadata must not bypass student signup requirements';
  exception when not_null_violation then null;
  end;
end;
$$;

rollback;
