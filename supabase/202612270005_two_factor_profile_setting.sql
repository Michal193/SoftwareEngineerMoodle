-- AB#244: storage for the profile setting. The activation API is deployed separately.
begin;

alter table public.profiles
  add column if not exists is_2fa_enabled boolean not null default false;

do $$
begin
  if has_column_privilege('anon', 'public.profiles', 'is_2fa_enabled', 'UPDATE')
     or has_column_privilege('authenticated', 'public.profiles', 'is_2fa_enabled', 'UPDATE') then
    raise exception 'The profile 2FA setting must only be writable by trusted server code';
  end if;
end $$;

commit;
