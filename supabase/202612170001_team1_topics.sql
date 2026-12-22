create table if not exists public.topics (
  id text primary key default gen_random_uuid()::text,
  course_id text not null,
  title text not null,
  created_at timestamptz not null default now()
);
alter table public.topics enable row level security;
drop policy if exists "topics read" on public.topics;
drop policy if exists "topics insert" on public.topics;
drop policy if exists "topics update" on public.topics;
drop policy if exists "topics delete" on public.topics;
drop policy if exists "topics service role insert" on public.topics;
drop policy if exists "topics service role update" on public.topics;
drop policy if exists "topics service role delete" on public.topics;
revoke insert, update, delete on public.topics from public, anon, authenticated;
grant insert, update, delete on public.topics to service_role;
create policy "topics read" on public.topics for select using (true);
create policy "topics service role insert"
  on public.topics for insert to service_role
  with check (auth.role() = 'service_role');
create policy "topics service role update"
  on public.topics for update to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');
create policy "topics service role delete"
  on public.topics for delete to service_role
  using (auth.role() = 'service_role');
alter table public.topics
  drop constraint if exists topics_title_non_empty;
alter table public.topics
  add constraint topics_title_non_empty check (trim(title) <> '');
drop index if exists public.topics_course_title_unique_idx;
create unique index topics_course_title_unique_idx
  on public.topics (course_id, lower(btrim(title)));
