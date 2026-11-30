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
create policy "materials read" on public.materials for select using (true);
create policy "materials insert" on public.materials for insert with check (true);
create policy "materials update" on public.materials for update using (true) with check (true);
