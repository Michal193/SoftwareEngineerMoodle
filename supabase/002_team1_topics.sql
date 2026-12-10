create table if not exists public.topics (
  id text primary key default gen_random_uuid()::text,
  course_id text not null,
  title text not null,
  created_at timestamptz not null default now()
);
create unique index if not exists topics_course_title_unique_idx
  on public.topics (course_id, lower(trim(title)));
alter table public.topics enable row level security;
drop policy if exists "topics read" on public.topics;
drop policy if exists "topics insert" on public.topics;
create policy "topics read" on public.topics for select using (true);
create policy "topics insert" on public.topics for insert with check (true);
alter table public.topics
  drop constraint if exists topics_title_non_empty;
alter table public.topics
  add constraint topics_title_non_empty check (trim(title) <> '');
