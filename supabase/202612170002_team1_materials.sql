create table if not exists public.materials (
  id text primary key default gen_random_uuid()::text,
  course_id text not null,
  topic_id text references public.topics(id) on delete set null,
  title text not null,
  file_name text not null,
  file_url text not null,
  created_at timestamptz not null default now()
);
alter table public.materials enable row level security;
drop policy if exists "materials read" on public.materials;
drop policy if exists "materials insert" on public.materials;
drop policy if exists "materials update" on public.materials;
drop policy if exists "materials delete" on public.materials;
drop policy if exists "materials service role insert" on public.materials;
drop policy if exists "materials service role update" on public.materials;
drop policy if exists "materials service role delete" on public.materials;
revoke insert, update, delete on public.materials from public, anon, authenticated;
grant insert, update, delete on public.materials to service_role;
create policy "materials read" on public.materials for select using (true);
create policy "materials service role insert"
  on public.materials for insert to service_role
  with check (auth.role() = 'service_role');
create policy "materials service role update"
  on public.materials for update to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');
create policy "materials service role delete"
  on public.materials for delete to service_role
  using (auth.role() = 'service_role');
