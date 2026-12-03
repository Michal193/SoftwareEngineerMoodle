-- #237: user roles. Run once in Supabase -> SQL Editor (safe to re-run).
-- The role is read from this table with the user's own access_token (RLS),
-- NOT from a custom JWT claim.
create table if not exists public.user_roles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  role text not null check (role in ('student', 'teacher', 'admin')),
  created_at timestamptz not null default now()
);

alter table public.user_roles enable row level security;

-- A signed-in user may read ONLY her/his own role row.
-- No insert/update/delete policy on purpose: users cannot grant themselves a role.
-- Roles are assigned by an admin (SQL Editor / future admin endpoint).
drop policy if exists "user_roles read own" on public.user_roles;
create policy "user_roles read own" on public.user_roles
  for select to authenticated
  using (auth.uid() = user_id);
