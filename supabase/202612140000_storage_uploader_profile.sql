-- An administrator provisions the dedicated Storage uploader for AB#51.
-- Its trusted Auth app_metadata identifies it as a machine account.
begin;

-- When the later Core import migration is installed, leave its enhanced
-- trigger function in place instead of reverting its role and audit checks.
do $migration$
begin
  if not exists (
    select 1 from pg_proc p
    where p.oid = to_regprocedure('public.create_signup_profile()')
      and position('core-import-v1' in p.prosrc) > 0
  ) then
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
  end if;
end;
$migration$;
revoke all on function public.create_signup_profile() from public, anon, authenticated;

commit;
