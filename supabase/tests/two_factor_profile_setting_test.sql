-- AB#244: compatibility with the profile signup trigger and column permissions.
begin;

do $$
begin
  if exists (select from public.profiles where is_2fa_enabled is distinct from false) then
    raise exception 'Existing synthetic profiles must default to 2FA disabled';
  end if;
  if not has_column_privilege('authenticated', 'public.profiles', 'mobile_phone', 'UPDATE') then
    raise exception 'The existing permission for phone updates was lost';
  end if;
  if has_column_privilege('authenticated', 'public.profiles', 'is_2fa_enabled', 'UPDATE')
     or has_column_privilege('anon', 'public.profiles', 'is_2fa_enabled', 'UPDATE') then
    raise exception 'A browser-facing role can update the 2FA setting';
  end if;
end $$;

insert into auth.users(id, email, raw_user_meta_data)
values ('88888888-8888-4888-8888-888888888888', 'two-factor@example.invalid',
        '{"first_name":"Synthetic","last_name":"Student","national_id":"000000059","is_2fa_enabled":true}');

do $$
begin
  if not exists (
    select from public.profiles
    where email = 'two-factor@example.invalid' and is_2fa_enabled = false
  ) then
    raise exception 'Signup must produce a profile with 2FA disabled';
  end if;
end $$;

rollback;
