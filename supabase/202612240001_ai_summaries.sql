-- Generated content is separate from the student's manually saved library.
create table if not exists public.ai_summaries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  source_text text not null check (length(source_text) <= 50000 and source_text ~ '[^[:space:]]'),
  summary text not null check (length(summary) <= 50000 and summary ~ '[^[:space:]]'),
  detail_level text not null check (detail_level in ('short', 'detailed')),
  created_at timestamptz not null default now()
);

alter table public.ai_summaries enable row level security;
revoke all on public.ai_summaries from public, anon, authenticated;
grant insert (source_text, summary, detail_level) on public.ai_summaries to authenticated;

drop policy if exists ai_summaries_insert_own on public.ai_summaries;
create policy ai_summaries_insert_own on public.ai_summaries
  for insert to authenticated with check (user_id = (select auth.uid()));
