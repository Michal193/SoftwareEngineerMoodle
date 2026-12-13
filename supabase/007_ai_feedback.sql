-- Task 157: approval and editing status of the AI feedback (US 87).
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON public.profiles (id, role, status) - tasks 218/220. Run that migration first.
--
-- Access model (the database enforces it, the backend only uses the anon key + the user's token):
--   * An active lecturer / teaching assistant can read all feedback, create drafts, edit, approve, reject.
--   * A student reads only her own APPROVED feedback.
--   * Approved feedback is final. Editing a rejected feedback puts it back to 'pending'.
--   * reviewed_by / reviewed_at are filled by the database, a client cannot choose them.

create table if not exists public.ai_feedback (
  id bigint generated always as identity primary key,
  student_id uuid not null references public.profiles(id) on delete cascade,
  assignment_id text not null check (length(btrim(assignment_id)) between 1 and 100),
  submission_id text not null unique check (length(btrim(submission_id)) between 1 and 100),
  feedback_text text not null check (length(btrim(feedback_text)) between 1 and 5000),
  score numeric(5, 2) check (score >= 0 and score <= 100),
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
  reviewed_by uuid references public.profiles(id),
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ai_feedback_approved_is_complete check (
    status <> 'approved' or (score is not null and reviewed_by is not null and reviewed_at is not null)
  )
);

comment on table public.ai_feedback is 'AI feedback drafts reviewed by the teaching staff (US 87 / task 157).';

create index if not exists ai_feedback_student_idx on public.ai_feedback (student_id);
create index if not exists ai_feedback_status_idx on public.ai_feedback (status);

-- security invoker: reads only the caller's own profile row, through the profiles RLS.
create or replace function public.is_teaching_staff()
returns boolean language sql stable security invoker set search_path = '' as $$
  select exists (
    select 1 from public.profiles
    where id = auth.uid()
      and role in ('lecturer', 'teaching_assistant')
      and status = 'active'
  );
$$;
revoke all on function public.is_teaching_staff() from public, anon;
grant execute on function public.is_teaching_staff() to authenticated;

create or replace function public.ai_feedback_before_update()
returns trigger language plpgsql set search_path = '' as $$
begin
  if old.status = 'approved' then
    raise exception 'approved feedback is final';
  end if;

  if new.status = old.status
     and (new.feedback_text is distinct from old.feedback_text or new.score is distinct from old.score) then
    new.status := 'pending';
  end if;

  if new.status = 'pending' then
    new.reviewed_by := null;
    new.reviewed_at := null;
  elsif new.status is distinct from old.status then
    new.reviewed_by := auth.uid();
    new.reviewed_at := now();
  end if;

  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists ai_feedback_review on public.ai_feedback;
create trigger ai_feedback_review before update on public.ai_feedback
  for each row execute function public.ai_feedback_before_update();

alter table public.ai_feedback enable row level security;

revoke all on table public.ai_feedback from anon, authenticated;
grant select on table public.ai_feedback to authenticated;
-- Column grants: status cannot be chosen at creation, the reviewer columns can never be written.
grant insert (student_id, assignment_id, submission_id, feedback_text, score)
  on public.ai_feedback to authenticated;
grant update (feedback_text, score, status) on public.ai_feedback to authenticated;

drop policy if exists "ai_feedback read" on public.ai_feedback;
create policy "ai_feedback read" on public.ai_feedback for select to authenticated
  using (public.is_teaching_staff() or (student_id = (select auth.uid()) and status = 'approved'));

drop policy if exists "ai_feedback staff insert" on public.ai_feedback;
create policy "ai_feedback staff insert" on public.ai_feedback for insert to authenticated
  with check (public.is_teaching_staff() and status = 'pending');

drop policy if exists "ai_feedback staff update" on public.ai_feedback;
create policy "ai_feedback staff update" on public.ai_feedback for update to authenticated
  using (public.is_teaching_staff())
  with check (public.is_teaching_staff());
