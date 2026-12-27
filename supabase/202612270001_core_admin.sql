-- #265. PREPARED migration: deploy first to isolated test, after profiles/audit.
-- Private functions are callable by a dedicated server DB login only, never PostgREST.
begin;
create schema if not exists app_private;
revoke all on schema app_private from public, anon, authenticated, service_role;
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'moodle_core_api') then
    create role moodle_core_api nologin nosuperuser nocreatedb nocreaterole nobypassrls;
  end if;
end $$;
grant usage on schema app_private to moodle_core_api;

create table if not exists app_private.core_import_events (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  actor_id uuid not null,
  target_user_id uuid not null,
  role text not null check (role in ('student','lecturer','teaching_assistant'))
);
alter table app_private.core_import_events enable row level security;
revoke all on app_private.core_import_events from public, anon, authenticated, service_role, moodle_core_api;

create or replace function app_private.core_is_admin(actor uuid)
returns boolean language plpgsql security definer set search_path = '' as $$
declare p public.profiles;
begin
  -- Held to the end of the server transaction, preventing concurrent demotion.
  select * into p from public.profiles where id=actor for share;
  return coalesce(p.role='admin' and p.status='active', false);
end $$;

create or replace function app_private.core_import_conflict(actor uuid, nid text, mail text)
returns text language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.core_is_admin(actor) then raise insufficient_privilege; end if;
  if exists(select 1 from public.profiles where national_id=nid) then return 'national_id_exists'; end if;
  -- Includes Auth accounts that have no Moodle profile, without returning their data.
  if exists(select 1 from auth.users where lower(email)=lower(mail)) then return 'email_exists'; end if;
  return null;
end $$;

create or replace function app_private.core_existing_ids(actor uuid, requested text[])
returns table(national_id text) language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.core_is_admin(actor) then raise insufficient_privilege; end if;
  if coalesce(array_length(requested,1),0)>1000 then raise invalid_parameter_value; end if;
  return query select p.national_id from public.profiles p where p.national_id=any(requested);
end $$;

create or replace function app_private.core_import_matches(actor uuid, target uuid, nid text, mail text, requested_role text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.core_is_admin(actor) then raise insufficient_privilege; end if;
  return exists(select 1 from public.profiles p join auth.users u on u.id=p.id
    where p.id=target and p.national_id=nid and p.email=mail and lower(u.email)=mail
      and p.role=requested_role and p.status='active');
end $$;

create or replace function app_private.core_read_audit(actor uuid, before_id bigint, page_size integer)
returns setof public.audit_log language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.core_is_admin(actor) then raise insufficient_privilege; end if;
  if page_size is null or page_size<1 or page_size>200 then raise invalid_parameter_value; end if;
  return query select * from public.audit_log a
    where before_id is null or a.id<before_id order by a.id desc limit page_size;
end $$;

create or replace function public.create_signup_profile()
returns trigger language plpgsql security definer set search_path = '' as $$
declare import_role text := new.raw_app_meta_data ->> 'moodle_import_role';
        importer uuid;
begin
  -- core-import-v1: retain the existing trusted Storage uploader exception.
  if new.raw_app_meta_data ->> 'storage_role' = 'course_materials_uploader' then return new; end if;
  if import_role is not null then
    if import_role not in ('student','lecturer','teaching_assistant') then raise invalid_parameter_value; end if;
    importer := (new.raw_app_meta_data ->> 'moodle_import_actor')::uuid;
    if not app_private.core_is_admin(importer) then raise insufficient_privilege; end if;
  end if;
  insert into public.profiles(id,first_name,last_name,national_id,email,role,status)
  values(new.id,btrim(new.raw_user_meta_data->>'first_name'),btrim(new.raw_user_meta_data->>'last_name'),
    new.raw_user_meta_data->>'national_id',lower(btrim(new.email)),coalesce(import_role,'student'),'active');
  if import_role is not null then
    insert into app_private.core_import_events(actor_id,target_user_id,role)
    values(importer,new.id,import_role);
  end if;
  return new;
end $$;
revoke all on function public.create_signup_profile() from public,anon,authenticated,service_role;

create or replace function app_private.core_import_ready(actor uuid)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.core_is_admin(actor) then raise insufficient_privilege; end if;
  return exists(select 1 from pg_trigger t
    where t.tgrelid='auth.users'::regclass and t.tgname='on_auth_user_created_profile'
      and t.tgfoid='public.create_signup_profile()'::regprocedure and t.tgenabled in ('O','A'))
    and position('core-import-v1' in pg_get_functiondef('public.create_signup_profile()'::regprocedure))>0;
end $$;

revoke all on function app_private.core_is_admin(uuid) from public,anon,authenticated,service_role;
revoke all on function app_private.core_import_conflict(uuid,text,text) from public,anon,authenticated,service_role;
revoke all on function app_private.core_existing_ids(uuid,text[]) from public,anon,authenticated,service_role;
revoke all on function app_private.core_import_matches(uuid,uuid,text,text,text) from public,anon,authenticated,service_role;
revoke all on function app_private.core_read_audit(uuid,bigint,integer) from public,anon,authenticated,service_role;
revoke all on function app_private.core_import_ready(uuid) from public,anon,authenticated,service_role;
grant execute on function app_private.core_is_admin(uuid), app_private.core_import_conflict(uuid,text,text),
 app_private.core_existing_ids(uuid,text[]), app_private.core_import_matches(uuid,uuid,text,text,text),
 app_private.core_read_audit(uuid,bigint,integer), app_private.core_import_ready(uuid) to moodle_core_api;
-- No LOGIN, password or membership is created. An owner provisions the dedicated
-- server login and grants moodle_core_api through the deployment secret process.
commit;
