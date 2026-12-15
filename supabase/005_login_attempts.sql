-- #203: persistent state writable only by a trusted backend database connection.
-- No anonymous/authenticated RPC, reset, insert, select or update grants.
begin;
create table if not exists public.login_attempts (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  failed_attempts integer not null default 0 check (failed_attempts between 0 and 3),
  locked boolean not null default false,
  updated_at timestamptz not null default now(),
  check (locked = (failed_attempts = 3))
);
alter table public.login_attempts enable row level security;
revoke all on public.login_attempts from public, anon, authenticated;
commit;
