-- Local test double for Supabase database primitives, NOT the real Auth service.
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
create function auth.uid() returns uuid language sql stable as $$
  select nullif(nullif(current_setting('request.jwt.claims', true),'')::jsonb->>'sub','')::uuid
$$;
create function auth.role() returns text language sql stable as $$
  select nullif(current_setting('request.jwt.claims', true),'')::jsonb->>'role'
$$;
grant usage on schema auth to anon,authenticated,service_role;
grant execute on function auth.uid(),auth.role() to anon,authenticated,service_role;
-- A permanent test marker guards the runner against an accidental live target.
create table public.moodle_synthetic_test_marker (synthetic_only boolean check(synthetic_only));
insert into public.moodle_synthetic_test_marker values(true);
