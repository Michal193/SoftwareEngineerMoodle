-- Azure Task #169 (User Story #89): Automatic Email Reminder Before Submission Deadline.
-- Run in Supabase -> SQL Editor. Safe to re-run (idempotent).
--
-- Depends on:
--   * public.assignments (007_team1_assignments.sql)
--   * public.course_catalog & public.course_memberships (202612140002_course_memberships.sql)
--   * public.profiles (004_profiles.sql)
--   * public.notification_preferences (002_notification_preferences.sql)
--   * TODO(US #60): public.submissions (owned by backend-courses). When public.submissions is
--     deployed, get_pending_assignment_reminders automatically detects it via to_regclass()
--     and excludes students who have already submitted using a set-based NOT EXISTS anti-join.
--   * TODO(backend-courses): public.assignments currently has no status/is_open/is_archived
--     column. Once added, get_pending_assignment_reminders automatically filters to open
--     assignments only and excludes closed/draft/archived rows.

-- 1. Delivery log table for idempotency & duplicate prevention (owned by backend-analytics).
-- Keeps cross-service boundaries decoupled (no direct FK to tables owned by other services).
-- Including due_date in the unique key ensures:
--   (a) Re-running the daily job within the same 24h window never sends duplicate emails.
--   (b) If a lecturer later extends due_date, the student can still receive a reminder for
--       the new deadline.
create table if not exists public.assignment_reminder_deliveries (
  id bigint generated always as identity primary key,
  assignment_id text not null check (length(btrim(assignment_id)) >= 1),
  course_id text not null check (length(btrim(course_id)) >= 1),
  student_id uuid not null,
  due_date timestamptz not null,
  channel text not null default 'email'
    constraint assignment_reminder_deliveries_channel_check
      check (channel in ('email')),
  sent_at timestamptz not null default now(),
  constraint assignment_reminder_deliveries_unique
    unique (assignment_id, student_id, due_date, channel)
);

comment on table public.assignment_reminder_deliveries is
  'Tracks sent 24-hour assignment deadline reminders for idempotency (US #89 / Task #169).';

-- 2. Indexes supporting fast 5,000+ student batch lookups and retention/audit queries.
create index if not exists idx_assignment_reminder_deliveries_student
  on public.assignment_reminder_deliveries (student_id, sent_at desc);

create index if not exists idx_assignment_reminder_deliveries_due_date
  on public.assignment_reminder_deliveries (due_date);

-- 3. Row Level Security (RLS) & least-privilege grants.
alter table public.assignment_reminder_deliveries enable row level security;

revoke all on table public.assignment_reminder_deliveries from public, anon, authenticated;
grant select on table public.assignment_reminder_deliveries to authenticated;
grant select, insert, update, delete on table public.assignment_reminder_deliveries to service_role;

drop policy if exists "assignment_reminder_deliveries select own"
  on public.assignment_reminder_deliveries;
drop policy if exists "assignment_reminder_deliveries service all"
  on public.assignment_reminder_deliveries;

create policy "assignment_reminder_deliveries select own"
  on public.assignment_reminder_deliveries
  for select
  to authenticated
  using ((select auth.uid()) = student_id);

create policy "assignment_reminder_deliveries service all"
  on public.assignment_reminder_deliveries
  for all
  to service_role
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');

-- 4. Set-based, paginated RPC function to fetch enrolled students who have NOT submitted
--    an OPEN assignment whose due_date falls inside (p_window_start, p_window_end] (UTC).
--    Designed for 5,000+ student scale with zero N+1 queries.
create or replace function public.get_pending_assignment_reminders(
  p_window_start timestamptz default now(),
  p_window_end timestamptz default (now() + interval '24 hours'),
  p_limit integer default 1000,
  p_offset integer default 0
)
returns table (
  student_id uuid,
  student_email text,
  student_name text,
  course_id text,
  course_name text,
  assignment_id text,
  assignment_title text,
  due_date timestamptz,
  assignment_status text
)
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_limit integer := greatest(1, least(coalesce(p_limit, 1000), 5000));
  v_offset integer := greatest(0, coalesce(p_offset, 0));
  v_has_submissions boolean := to_regclass('public.submissions') is not null;
  v_submission_student_col text := null;
  v_submission_has_status boolean := false;
  v_submissions_predicate text := '';
  v_sql text;
begin
  -- Guard cleanly if required upstream tables are not yet provisioned.
  if to_regclass('public.assignments') is null
     or to_regclass('public.course_catalog') is null
     or to_regclass('public.course_memberships') is null
     or to_regclass('public.profiles') is null
  then
    return;
  end if;

  if p_window_start is null or p_window_end is null or p_window_end <= p_window_start then
    return;
  end if;

  -- Dynamically build an index-friendly NOT EXISTS predicate against public.submissions
  -- once Team 2 deploys US #60, without altering or breaking cross-team tables.
  if v_has_submissions then
    select c.column_name
      into v_submission_student_col
    from information_schema.columns c
    where c.table_schema = 'public'
      and c.table_name = 'submissions'
      and c.column_name in ('student_id', 'user_id')
    order by case c.column_name when 'student_id' then 1 else 2 end
    limit 1;

    select exists (
      select 1
      from information_schema.columns c
      where c.table_schema = 'public'
        and c.table_name = 'submissions'
        and c.column_name = 'status'
    ) into v_submission_has_status;

    if v_submission_student_col is not null then
      v_submissions_predicate := format(
        'and not exists (
           select 1
           from public.submissions s
           where s.assignment_id::text = a.id
             and s.%I::text = p.id::text %s
         )',
        v_submission_student_col,
        case
          when v_submission_has_status
            then 'and coalesce(lower(nullif(btrim(s.status::text), '''')), ''submitted'') <> ''draft'''
          else ''
        end
      );
    end if;
  end if;

  v_sql := format(
    $query$
      select
        p.id as student_id,
        p.email as student_email,
        nullif(btrim(concat_ws(' ', p.first_name, p.last_name)), '') as student_name,
        c.id as course_id,
        c.title as course_name,
        a.id as assignment_id,
        a.title as assignment_title,
        a.due_date as due_date,
        coalesce(lower(nullif(btrim(to_jsonb(a) ->> 'status'), '')), 'open') as assignment_status
      from public.assignments a
      join public.course_catalog c
        on c.id = a.course_id
      join public.course_memberships m
        on m.course_id = a.course_id
       and m.role = 'student'
      join public.profiles p
        on p.id = m.user_id
       and p.role = 'student'
       and p.status = 'active'
      left join public.notification_preferences np
        on np.user_id = p.id
       and np.notification_type = 'assignment_reminders'
      where a.due_date > $1
        and a.due_date <= $2
        and coalesce(lower(nullif(btrim(to_jsonb(a) ->> 'status'), '')), 'open') in ('open', 'published', 'active')
        and coalesce((to_jsonb(a) ->> 'is_open')::boolean, true) = true
        and coalesce((to_jsonb(a) ->> 'is_archived')::boolean, false) = false
        and coalesce(np.email_enabled, true) = true
        and coalesce(np.frequency, 'immediate') <> 'none'
        and not exists (
          select 1
          from public.assignment_reminder_deliveries d
          where d.assignment_id = a.id
            and d.student_id = p.id
            and d.due_date = a.due_date
            and d.channel = 'email'
        )
        %s
      order by a.due_date asc, a.id asc, p.id asc
      limit $3
      offset $4
    $query$,
    v_submissions_predicate
  );

  return query execute v_sql using p_window_start, p_window_end, v_limit, v_offset;
end;
$$;

-- Restrict execution strictly to service_role (never expose student emails to anon/authenticated).
revoke all on function public.get_pending_assignment_reminders(timestamptz, timestamptz, integer, integer)
  from public, anon, authenticated;
grant execute on function public.get_pending_assignment_reminders(timestamptz, timestamptz, integer, integer)
  to service_role;
