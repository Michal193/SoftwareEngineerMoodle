-- Task 149: Design the Database Model for Improvement Suggestions (US 85).
-- Run in Supabase -> SQL Editor. Safe to re-run (it also replaces the policies of earlier versions of this file).
-- Stores the improvement suggestions generated per assignment and submission.
--
-- Access model (US 85, acceptance criteria 5 and 6):
--   * A student can read ONLY her own suggestions, and ONLY once they are published (is_published = true).
--     Unpublished drafts are never visible to students.
--   * Only the backend (service_role) can insert or update. The anon role has no access at all,
--     and logged-in users (authenticated) can only SELECT, through the policy below.
--   * To show suggestions to a student, the backend must query Supabase with that student's login token
--     (Authorization: Bearer <student JWT>); the anon key alone sees nothing.
--   * Generating and publishing suggestions (teaching assistant approval) is done by the backend with the
--     service key. Letting TAs / lecturers read drafts directly would need an extra policy later.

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

-- Remove the policies of earlier versions of this file (including the too-open ones).
drop policy if exists "improvement_suggestions select own published" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions insert service" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions update service" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions read" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions insert" on public.improvement_suggestions;
drop policy if exists "improvement_suggestions update" on public.improvement_suggestions;

-- Second line of defence besides RLS: take back the default privileges of the public roles.
revoke all on table public.improvement_suggestions from anon;
revoke all on table public.improvement_suggestions from authenticated;
grant select on table public.improvement_suggestions to authenticated;

-- A student reads only her own PUBLISHED suggestions.
create policy "improvement_suggestions select own published"
  on public.improvement_suggestions for select to authenticated
  using ((select auth.uid()) = user_id and is_published);

-- Writes go through the backend with the service role (same pattern as public.notifications).
create policy "improvement_suggestions insert service"
  on public.improvement_suggestions for insert to service_role
  with check (auth.role() = 'service_role');

create policy "improvement_suggestions update service"
  on public.improvement_suggestions for update to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');
