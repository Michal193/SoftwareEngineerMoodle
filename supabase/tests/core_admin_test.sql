-- Synthetic test DB ONLY: all changes roll back. Auth API is tested separately.
begin;
do $$ begin
  if current_database()<>'moodle_sprint2_test' then raise exception 'Wrong test database'; end if;
end $$;

insert into auth.users(id,email,raw_user_meta_data) values
 ('22222222-2222-4222-8222-222222222222','admin@example.invalid',
  '{"first_name":"Synthetic","last_name":"Admin","national_id":"000000026"}');
update public.profiles set role='admin' where id='22222222-2222-4222-8222-222222222222';

do $$ begin
  if not app_private.core_import_ready('22222222-2222-4222-8222-222222222222') then
    raise exception 'Import trigger not ready';
  end if;
  if app_private.core_is_admin('11111111-1111-4111-8111-111111111111') then
    raise exception 'Student treated as admin';
  end if;
end $$;
set local role moodle_core_api;
do $$ begin
  if app_private.core_import_conflict('22222222-2222-4222-8222-222222222222','000000018','new@example.invalid')<>'national_id_exists' then
    raise exception 'Duplicate ID missed';
  end if;
  begin
    perform 1 from public.profiles;
    raise exception 'Direct profile read permitted';
  exception when insufficient_privilege then null; end;
  begin
    perform * from app_private.core_existing_ids('11111111-1111-4111-8111-111111111111',array['000000018']);
    raise exception 'Student obtained existing IDs';
  exception when insufficient_privilege then null; end;
end $$;
reset role;

-- User metadata cannot assign a role. Trusted app metadata is a separate channel.
insert into auth.users(id,email,raw_user_meta_data) values
 ('33333333-3333-4333-8333-333333333333','spoof@example.invalid',
  '{"first_name":"Synthetic","last_name":"Spoof","national_id":"000000034","role":"admin","moodle_import_role":"admin"}');
do $$ begin
  if (select role from public.profiles where id='33333333-3333-4333-8333-333333333333')<>'student' then
    raise exception 'Untrusted role escalation';
  end if;
end $$;

-- The provider's admin create writes trusted metadata. Auth+profile+event atomic.
insert into auth.users(id,email,raw_user_meta_data,raw_app_meta_data) values
 ('44444444-4444-4444-8444-444444444444','lecturer@example.invalid',
  '{"first_name":"Synthetic","last_name":"Lecturer","national_id":"000000042"}',
  '{"moodle_import_role":"lecturer","moodle_import_actor":"22222222-2222-4222-8222-222222222222"}');
do $$ begin
  if not app_private.core_import_matches('22222222-2222-4222-8222-222222222222',
      '44444444-4444-4444-8444-444444444444','000000042','lecturer@example.invalid','lecturer') then
    raise exception 'Imported profile mismatch';
  end if;
  if not exists(select 1 from app_private.core_import_events where target_user_id='44444444-4444-4444-8444-444444444444') then
    raise exception 'Import audit missing';
  end if;
  begin
    insert into auth.users(id,email,raw_user_meta_data) values
      ('55555555-5555-4555-8555-555555555555','duplicate@example.invalid',
       '{"first_name":"Synthetic","last_name":"Duplicate","national_id":"000000042"}');
    raise exception 'Duplicate accepted';
  exception when unique_violation then null; end;
  if exists(select 1 from auth.users where id='55555555-5555-4555-8555-555555555555') then
    raise exception 'Orphan Auth user after duplicate';
  end if;
end $$;
update public.profiles set status='blocked' where id='22222222-2222-4222-8222-222222222222';
do $$ begin
  if app_private.core_is_admin('22222222-2222-4222-8222-222222222222') then
    raise exception 'Blocked admin allowed';
  end if;
end $$;
set local role authenticated;
do $$ begin
  begin
    perform app_private.core_is_admin('22222222-2222-4222-8222-222222222222');
    raise exception 'API role obtained private SQL access';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
