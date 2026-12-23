-- Task 161: submission feedback and attachments schema with strict RLS.
-- Run in Supabase -> SQL Editor. Safe to re-run.
-- DEPENDS ON 004_profiles.sql, 202612140002_course_memberships.sql, and 202612160002_ai_feedback.sql
-- (reuses public.is_course_staff and public.is_student_of_my_course).
--
-- Access model:
--   * Active lecturer / teaching assistant of the course can read, create, update, and delete
--     feedback and attachments for students in their course.
--   * A student can read ONLY her own submission feedback and attachments (never another student's).
--   * Students and anon users cannot insert, update, or delete feedback or attachments.
--   * service_role retains full access for server-side jobs.

create table if not exists public.submission_feedback (
  id bigint generated always as identity primary key,
  student_id uuid not null references public.profiles(id) on delete cascade,
  course_id text not null references public.course_catalog(id) on delete cascade,
  assignment_id text not null check (length(btrim(assignment_id)) between 1 and 100),
  submission_id text not null check (length(btrim(submission_id)) between 1 and 100),
  author_id uuid references public.profiles(id) on delete set null,
  source_type text not null default 'lecturer' check (source_type in ('lecturer', 'ai')),
  body text not null check (length(btrim(body)) between 1 and 5000),
  insights jsonb not null default '[]'::jsonb check (jsonb_typeof(insights) = 'array'),
  recommendations jsonb not null default '[]'::jsonb check (jsonb_typeof(recommendations) = 'array'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.submission_feedback is 'Lecturer comments and AI-generated feedback on student submissions (task 161).';

create index if not exists submission_feedback_student_idx on public.submission_feedback (student_id);
create index if not exists submission_feedback_course_idx on public.submission_feedback (course_id);
create index if not exists submission_feedback_submission_idx on public.submission_feedback (submission_id);

create table if not exists public.feedback_attachments (
  id bigint generated always as identity primary key,
  feedback_id bigint not null references public.submission_feedback(id) on delete cascade,
  file_name text not null check (length(btrim(file_name)) between 1 and 255),
  storage_path text not null check (length(btrim(storage_path)) between 1 and 500),
  mime_type text not null check (length(btrim(mime_type)) between 1 and 127),
  size_bytes bigint not null check (size_bytes > 0),
  uploaded_by uuid references public.profiles(id) on delete set null,
  created_at timestamptz not null default now()
);

comment on table public.feedback_attachments is 'File attachments linked to submission feedback items (task 161).';

create index if not exists feedback_attachments_feedback_idx on public.feedback_attachments (feedback_id);

-- Keep updated_at and author_id / uploaded_by consistent server-side.
create or replace function public.submission_feedback_set_metadata()
returns trigger language plpgsql set search_path = '' as $$
begin
  if tg_op = 'INSERT' then
    if new.author_id is null then
      new.author_id := auth.uid();
    end if;
    new.created_at := now();
  end if;
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists submission_feedback_metadata on public.submission_feedback;
create trigger submission_feedback_metadata
  before insert or update on public.submission_feedback
  for each row execute function public.submission_feedback_set_metadata();

-- Lock down privileges, then grant explicitly.
alter table public.submission_feedback enable row level security;
alter table public.feedback_attachments enable row level security;

revoke all on table public.submission_feedback from public, anon, authenticated;
revoke all on table public.feedback_attachments from public, anon, authenticated;

grant select, insert, update, delete on table public.submission_feedback to authenticated, service_role;
grant select, insert, update, delete on table public.feedback_attachments to authenticated, service_role;

-- submission_feedback RLS policies
drop policy if exists "submission_feedback read" on public.submission_feedback;
create policy "submission_feedback read" on public.submission_feedback
  for select to authenticated
  using (
    public.is_course_staff(course_id)
    or student_id = (select auth.uid())
  );

drop policy if exists "submission_feedback staff insert" on public.submission_feedback;
create policy "submission_feedback staff insert" on public.submission_feedback
  for insert to authenticated
  with check (public.is_student_of_my_course(course_id, student_id));

drop policy if exists "submission_feedback staff update" on public.submission_feedback;
create policy "submission_feedback staff update" on public.submission_feedback
  for update to authenticated
  using (public.is_course_staff(course_id))
  with check (public.is_course_staff(course_id));

drop policy if exists "submission_feedback staff delete" on public.submission_feedback;
create policy "submission_feedback staff delete" on public.submission_feedback
  for delete to authenticated
  using (public.is_course_staff(course_id));

-- feedback_attachments RLS policies (inherit access from parent submission_feedback row)
drop policy if exists "feedback_attachments read" on public.feedback_attachments;
create policy "feedback_attachments read" on public.feedback_attachments
  for select to authenticated
  using (
    exists (
      select 1
      from public.submission_feedback f
      where f.id = feedback_id
        and (public.is_course_staff(f.course_id) or f.student_id = (select auth.uid()))
    )
  );

drop policy if exists "feedback_attachments staff insert" on public.feedback_attachments;
create policy "feedback_attachments staff insert" on public.feedback_attachments
  for insert to authenticated
  with check (
    exists (
      select 1
      from public.submission_feedback f
      where f.id = feedback_id
        and public.is_course_staff(f.course_id)
    )
  );

drop policy if exists "feedback_attachments staff update" on public.feedback_attachments;
create policy "feedback_attachments staff update" on public.feedback_attachments
  for update to authenticated
  using (
    exists (
      select 1
      from public.submission_feedback f
      where f.id = feedback_id
        and public.is_course_staff(f.course_id)
    )
  )
  with check (
    exists (
      select 1
      from public.submission_feedback f
      where f.id = feedback_id
        and public.is_course_staff(f.course_id)
    )
  );

drop policy if exists "feedback_attachments staff delete" on public.feedback_attachments;
create policy "feedback_attachments staff delete" on public.feedback_attachments
  for delete to authenticated
  using (
    exists (
      select 1
      from public.submission_feedback f
      where f.id = feedback_id
        and public.is_course_staff(f.course_id)
    )
  );
