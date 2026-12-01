-- Azure Task #165 (US #80): Design and Implement the Notifications Table for Grade & System Alerts.
-- Run in Supabase -> SQL Editor. Safe to re-run (idempotent).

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

-- 3. Row Level Security (RLS): users can only view and update their own notifications.
-- Inserts are permitted so backend-analytics / backend-courses can deliver notifications
-- for target students when using the project's anon key.
alter table public.notifications enable row level security;

drop policy if exists "notifications select own"
  on public.notifications;
drop policy if exists "notifications insert service"
  on public.notifications;
drop policy if exists "notifications update own"
  on public.notifications;

create policy "notifications select own"
  on public.notifications
  for select
  using (auth.uid() = user_id);

create policy "notifications insert service"
  on public.notifications
  for insert
  with check (true);

create policy "notifications update own"
  on public.notifications
  for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
