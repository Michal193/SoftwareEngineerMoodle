-- The host is a disposable PostgreSQL test double, NOT Supabase production.
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create schema auth;
create table auth.users (
    id uuid primary key,
    email text unique not null,
    raw_user_meta_data jsonb not null default '{}',
    raw_app_meta_data jsonb not null default '{}'
);
create function auth.jwt() returns jsonb language sql stable as $$
    select coalesce(nullif(current_setting('request.jwt.claims', true),'')::jsonb,'{}'::jsonb)
$$;
create function auth.uid() returns uuid language sql stable as $$
    select nullif(auth.jwt()->>'sub','')::uuid
$$;
create function auth.role() returns text language sql stable as $$
    select auth.jwt()->>'role'
$$;
grant usage on schema auth to anon,authenticated,service_role;
grant execute on function auth.jwt(),auth.uid(),auth.role() to anon,authenticated,service_role;
create schema storage;
create table storage.objects(id uuid primary key, owner_id uuid not null);
alter table storage.objects enable row level security;
grant usage on schema storage to authenticated;
grant select on storage.objects to authenticated;
create policy fixture_object_read on storage.objects for select to authenticated using (owner_id=auth.uid());
create table public.moodle_2fa_synthetic_marker (synthetic_only boolean check(synthetic_only));
insert into public.moodle_2fa_synthetic_marker values(true);
