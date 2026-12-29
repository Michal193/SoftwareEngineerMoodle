-- AB#244/243/252: pending sessions encrypted at rest and verified session markers.
-- Remains disabled until every data access path has been reviewed and tested.
begin;
create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;
do $$
begin
    if not exists (select from pg_extension e join pg_namespace n on n.oid=e.extnamespace
                   where e.extname='pgcrypto' and n.nspname='extensions') then
        raise exception 'pgcrypto must be installed in extensions before email 2FA deployment';
    end if;
end $$;
create table if not exists public.core_email_2fa_rollout (
    singleton boolean primary key default true check(singleton),
    enabled boolean not null default false
);
insert into public.core_email_2fa_rollout(singleton,enabled) values(true,false) on conflict do nothing;
create table if not exists public.core_pending_email_sessions (
    user_id uuid primary key references public.profiles(id) on delete cascade,
    challenge_hash text not null unique,
    encrypted_token bytea not null,
    expires_at timestamptz not null
);
create table if not exists public.core_verified_email_sessions (
    user_id uuid not null references public.profiles(id) on delete cascade,
    session_id uuid not null,
    expires_at timestamptz not null,
    primary key(user_id, session_id)
);
alter table public.core_email_2fa_rollout enable row level security;
alter table public.core_pending_email_sessions enable row level security;
alter table public.core_verified_email_sessions enable row level security;
revoke all on public.core_email_2fa_rollout, public.core_pending_email_sessions, public.core_verified_email_sessions
    from public,anon,authenticated,service_role;
-- Called by services with the caller JWT. Never trust an unsigned/decoded claim.
-- The database sees authenticated JWT claims after the gateway validates them.
create or replace function public.core_session_allowed()
returns boolean language sql stable security definer set search_path = '' as $$
    select exists (
        select from public.profiles p
        where p.id=auth.uid() and p.status='active'
          and (not p.is_2fa_enabled or exists (
            select from public.core_verified_email_sessions v
            where v.user_id=p.id
              and v.session_id::text=(auth.jwt()->>'session_id')
              and v.expires_at>now()
          ))
    )
$$;
revoke all on function public.core_session_allowed() from public,anon,service_role;
grant execute on function public.core_session_allowed() to authenticated;
commit;
