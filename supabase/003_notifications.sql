-- Azure Task #165 (US #80): Design and Implement the Notifications Table for Grade & System Alerts.
-- Run in Supabase -> SQL Editor. Safe to re-run (idempotent).
--
-- Note on frequency preferences ('daily' / 'weekly'):
--   Currently, 'daily' and 'weekly' preferences in public.notification_preferences still produce
--   immediate in-app rows in public.notifications whenever in_app_enabled = true and frequency <> 'none'.
--   Scheduled batch digest delivery is deferred to a future scheduler task.

-- 1. Notifications table (owned by backend-analytics)
-- Note: user_id is typed as uuid to match Supabase Auth (auth.uid()) and 002_notification_preferences.sql,
-- keeping cross-service boundaries decoupled (no direct FK to backend-core tables).
create table if not exists public.notifications (
  id bigint generated always as identity primary key,
  user_id uuid not null,
  notification_type text not null default 'grades'
    constraint notifications_type_check
      check (notification_type in (
        'grades',
        'assignment_reminders',
        'course_updates',
        'submissions',
        'system_alerts'
      )),
  title text not null,
  message text not null,
  link_url text,
  course_id text,
  assignment_id text,
  grade text,
  is_read boolean not null default false,
  read_at timestamptz,
  created_at timestamptz not null default now()
);

-- 2. Indexes for fast per-user notification queries
create index if not exists idx_notifications_user_created
  on public.notifications (user_id, created_at desc);

create index if not exists idx_notifications_user_unread
  on public.notifications (user_id, created_at desc)
  where is_read = false;

-- 3. Column-level privileges + Row Level Security (RLS)
-- Matches the repo's security pattern (see 002_improvement_suggestions.sql):
--   * anon has zero table access.
--   * authenticated users can only SELECT their own rows and UPDATE ONLY (is_read, read_at).
--   * service_role handles server-side inserts.
alter table public.notifications enable row level security;

revoke all on table public.notifications from anon;
revoke all on table public.notifications from authenticated;
grant select on table public.notifications to authenticated;
grant update (is_read, read_at) on table public.notifications to authenticated;

drop policy if exists "notifications select own"
  on public.notifications;
drop policy if exists "notifications insert service"
  on public.notifications;
drop policy if exists "notifications update own"
  on public.notifications;

create policy "notifications select own"
  on public.notifications
  for select
  to authenticated
  using ((select auth.uid()) = user_id);

create policy "notifications insert service"
  on public.notifications
  for insert
  to service_role
  with check (auth.role() = 'service_role');

create policy "notifications update own"
  on public.notifications
  for update
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

-- 4. Defense-in-depth trigger: block non-service_role callers from altering any column other than is_read/read_at.
create or replace function public.enforce_notifications_read_only_update()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    if new.id is distinct from old.id
      or new.user_id is distinct from old.user_id
      or new.notification_type is distinct from old.notification_type
      or new.title is distinct from old.title
      or new.message is distinct from old.message
      or new.link_url is distinct from old.link_url
      or new.course_id is distinct from old.course_id
      or new.assignment_id is distinct from old.assignment_id
      or new.grade is distinct from old.grade
      or new.created_at is distinct from old.created_at
    then
      raise exception 'Authenticated users may only update is_read and read_at on notifications'
        using errcode = '42501';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_notifications_read_only_update
  on public.notifications;

create trigger trg_notifications_read_only_update
  before update on public.notifications
  for each row
  execute function public.enforce_notifications_read_only_update();