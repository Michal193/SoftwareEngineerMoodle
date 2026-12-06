-- Task 149: Design the Database Model for Improvement Suggestions (US 85).
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- Stores the improvement suggestions generated per assignment and submission.

create table if not exists public.improvement_suggestions (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  assignment_id text not null,
  submission_id text not null,
  section text,
  suggestion_text text not null check (length(btrim(suggestion_text)) >= 1),
  is_published boolean not null default false,
  created_at timestamptz not null default now()
);

comment on table public.improvement_suggestions is 'Improvement suggestions generated per assignment submission (US 85 / task 149).';
comment on column public.improvement_suggestions.section is 'Relevant section/criterion of the assignment the suggestion refers to.';
comment on column public.improvement_suggestions.is_published is 'False until the teaching assistant approves; students must never see unpublished drafts.';

create index if not exists improvement_suggestions_submission_idx
  on public.improvement_suggestions (submission_id);
create index if not exists improvement_suggestions_user_assignment_idx
  on public.improvement_suggestions (user_id, assignment_id);

alter table public.improvement_suggestions enable row level security;

-- The services reach Supabase with the anon key (see CLAUDE.md), so the policies must
-- allow the anon role. Access control (a student only gets her own PUBLISHED suggestions,
-- drafts only for TA/lecturer) is enforced in the backend service, not in the database.
drop policy if exists "improvement_suggestions select own published" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions insert service" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions update service" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions read" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions insert" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions update" on public.improvement_suggestions;

create policy "improvement_suggestions read" on public.improvement_suggestions
  for select to anon, authenticated using (true);
create policy "improvement_suggestions insert" on public.improvement_suggestions
  for insert to anon, authenticated with check (true);
create policy "improvement_suggestions update" on public.improvement_suggestions
  for update to anon, authenticated using (true) with check (true);
