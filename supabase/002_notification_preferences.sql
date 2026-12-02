-- Azure Task #123 (US #90): Design and Implement the Notification Preferences Database Schema.
-- Run in Supabase -> SQL Editor. Safe to re-run (idempotent).

-- 1. Notification preferences table (owned by backend-analytics)
-- Note: user_id is typed as uuid to match Supabase Auth (auth.uid()) and keep
-- cross-service boundaries decoupled (no direct FK to backend-core tables).
create table if not exists public.notification_preferences (
  id bigint generated always as identity primary key,
  user_id uuid not null,
  notification_type text not null
    constraint notification_preferences_type_check
      check (notification_type in (
        'grades',
        'assignment_reminders',
        'course_updates',
        'submissions',
        'system_alerts'
      )),
  email_enabled boolean not null default true,
  in_app_enabled boolean not null default true,
  frequency text not null default 'immediate'
    constraint notification_preferences_frequency_check
      check (frequency in ('immediate', 'daily', 'weekly', 'none')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint notification_preferences_user_type_unique unique (user_id, notification_type)
);

-- 2. Indexes for fast preference lookups before sending notifications
-- Covers per-user + type lookups (index-only scan for delivery channels & frequency)
create index if not exists idx_notification_preferences_lookup
  on public.notification_preferences (user_id, notification_type)
  include (email_enabled, in_app_enabled, frequency);

-- Covers scheduled batch jobs for daily/weekly notification digests
create index if not exists idx_notification_preferences_digest
  on public.notification_preferences (frequency, notification_type)
  where frequency in ('daily', 'weekly');

-- 3. Automatic updated_at maintenance on row updates
create or replace function public.set_notification_preferences_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = pg_catalog.now();
  return new;
end;
$$;

drop trigger if exists trg_notification_preferences_updated_at
  on public.notification_preferences;

create trigger trg_notification_preferences_updated_at
  before update on public.notification_preferences
  for each row
  execute function public.set_notification_preferences_updated_at();

-- 4. Row Level Security (RLS): users can only view and manage their own preferences
alter table public.notification_preferences enable row level security;

drop policy if exists "notification_preferences select own"
  on public.notification_preferences;
drop policy if exists "notification_preferences insert own"
  on public.notification_preferences;
drop policy if exists "notification_preferences update own"
  on public.notification_preferences;
drop policy if exists "notification_preferences delete own"
  on public.notification_preferences;

create policy "notification_preferences select own"
  on public.notification_preferences
  for select
  using (auth.uid() = user_id);

create policy "notification_preferences insert own"
  on public.notification_preferences
  for insert
  with check (auth.uid() = user_id);

create policy "notification_preferences update own"
  on public.notification_preferences
  for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create policy "notification_preferences delete own"
  on public.notification_preferences
  for delete
  using (auth.uid() = user_id);
