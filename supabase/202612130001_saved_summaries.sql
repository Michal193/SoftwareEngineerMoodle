create table public.saved_summaries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  course_id text not null check (length(btrim(course_id)) > 0),
  material_id text not null check (length(btrim(material_id)) > 0),
  course_name text not null check (length(btrim(course_name)) > 0),
  material_name text not null check (length(btrim(material_name)) > 0),
  summary text not null check (length(btrim(summary)) between 1 and 50000),
  detail_level text not null check (detail_level in ('short', 'detailed')),
  created_at timestamptz not null default now()
);

create index saved_summaries_owner_created_idx
  on public.saved_summaries (user_id, created_at desc, id desc);

alter table public.saved_summaries enable row level security;
revoke all on public.saved_summaries from public, anon, authenticated, service_role;
grant select on public.saved_summaries to authenticated;
grant insert, select on public.saved_summaries to service_role;

create policy saved_summaries_read_own on public.saved_summaries
  for select to authenticated using ((select auth.uid()) = user_id);

-- Writes are restricted to the backend so every save can enforce course access
-- and resolve canonical names before inserting.
