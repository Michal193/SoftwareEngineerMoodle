-- #218 / #220. Review before applying to the shared Supabase project.
-- Existing Auth accounts require explicit profile completion; no invented IDs.
begin;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  first_name text not null check (length(btrim(first_name)) between 1 and 100),
  last_name text not null check (length(btrim(last_name)) between 1 and 100),
  national_id text not null unique check (national_id ~ '^[0-9]{9}$'),
  email text not null unique check (email = lower(btrim(email)) and length(email) between 3 and 254),
  mobile_phone text,
  role text not null check (role in ('student', 'lecturer', 'teaching_assistant', 'admin')),
  status text not null default 'active' check (status in ('active', 'blocked')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.profiles enable row level security;
-- Column grants are essential: RLS alone cannot restrict updates to mobile.
revoke all on public.profiles from public, anon, authenticated;
grant select on public.profiles to authenticated;
grant update (mobile_phone) on public.profiles to authenticated;

drop policy if exists profiles_read_own on public.profiles;
create policy profiles_read_own on public.profiles for select to authenticated
  using ((select auth.uid()) = id);
drop policy if exists profiles_update_own on public.profiles;
create policy profiles_update_own on public.profiles for update to authenticated
  using ((select auth.uid()) = id and status = 'active')
  with check ((select auth.uid()) = id and status = 'active');

create or replace function public.profiles_touch_updated_at()
returns trigger language plpgsql set search_path = '' as $$
begin
  new.updated_at = now();
  return new;
end;
$$;
revoke all on function public.profiles_touch_updated_at() from public, anon, authenticated;
drop trigger if exists profiles_updated_at on public.profiles;
create trigger profiles_updated_at before update on public.profiles
  for each row execute function public.profiles_touch_updated_at();

-- Runs within the Auth insert transaction. Untrusted metadata supplies only
-- personal fields; role/status/id/email are determined by the database.
-- Machine accounts get no profile. They are recognised only by app_metadata, which only an
-- administrator can set (a user cannot change it at sign-up):
--   * the Storage uploader (AB#51): the same check as 202612140000_storage_uploader_profile.sql,
--     kept here too so that running this file again does not remove it (review: Esther, #77)
--   * the availability monitor (AB#280): the condition on the trigger below
create or replace function public.create_signup_profile()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.raw_app_meta_data ->> 'storage_role' = 'course_materials_uploader' then
    return new;
  end if;

  insert into public.profiles (id, first_name, last_name, national_id, email, role, status)
  values (new.id, btrim(new.raw_user_meta_data ->> 'first_name'),
    btrim(new.raw_user_meta_data ->> 'last_name'),
    new.raw_user_meta_data ->> 'national_id', lower(btrim(new.email)), 'student', 'active');
  return new;
end;
$$;
revoke all on function public.create_signup_profile() from public, anon, authenticated;
-- The availability monitor's Auth user (AB#280) is a machine, not a student: no profile for it.
-- app_metadata is set only by an administrator; a user cannot change it at sign-up, so nobody
-- can use this to sign up without a profile. Same condition as 202612270004 (Team 1), so running
-- this file again no longer removes it.
drop trigger if exists on_auth_user_created_profile on auth.users;
create trigger on_auth_user_created_profile after insert on auth.users
  for each row
  when (
    (new.raw_app_meta_data ->> 'machine_role') is distinct from 'availability_monitor'
    and (new.raw_app_meta_data ->> 'machine_role') is distinct from 'backup_reader'
  )
  execute function public.create_signup_profile();

commit;
