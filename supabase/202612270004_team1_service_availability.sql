-- AB#280 (US 109): monthly availability of every service, to compare with the 99% goal.
-- Run in Supabase -> SQL Editor. Safe to re-run (existing data is kept).
-- DEPENDS ON 004_profiles.sql. If that file is run again, run this one again after it.
--
-- How it works: the availability monitor (docker compose --profile monitor) checks the services
-- once a minute and calls record_service_checks(). One row per service per day holds two counters.
--
-- Access model (the database enforces it):
--   * Active admins read. Nobody else reads.
--   * Nobody writes to the table directly. The only way in is record_service_checks(), and only the
--     monitor's own Auth user may use it. An administrator creates that user with the app metadata
--     {"machine_role": "availability_monitor"}, which users cannot change themselves.
--   * Even the monitor is limited: only the five known services, the time comes from the database,
--     and only the first check of each minute counts.
begin;

create table if not exists public.service_availability_daily (
  service       text not null check (service in
                  ('frontend', 'backend-core', 'backend-courses', 'backend-ai', 'backend-analytics')),
  day           date not null, -- Israel date
  checks        integer not null default 0 check (checks >= 0),
  up_checks     integer not null default 0 check (up_checks between 0 and checks),
  last_check_at timestamptz not null,
  primary key (service, day)
);

comment on table public.service_availability_daily is
  'Checks per service per day, one check a minute (US 109 / AB#280). Written by record_service_checks().';

alter table public.service_availability_daily enable row level security;
revoke all on table public.service_availability_daily from public, anon, authenticated, service_role;
grant select on table public.service_availability_daily to authenticated;

drop policy if exists "service_availability_daily read admin" on public.service_availability_daily;
create policy "service_availability_daily read admin" on public.service_availability_daily
  for select to authenticated using (
    exists (
      select 1 from public.profiles p
      where p.id = (select auth.uid()) and p.role = 'admin' and p.status = 'active'
    )
  );

-- The monitor's user is a machine, not a student, so it must not get a profile. Only the condition
-- of Core's trigger (004_profiles.sql) is new. Core's function itself is not touched, so this file and
-- Core's own changes to the function can run in any order.
drop trigger if exists on_auth_user_created_profile on auth.users;
create trigger on_auth_user_created_profile after insert on auth.users
  for each row
  when ((new.raw_app_meta_data ->> 'machine_role') is distinct from 'availability_monitor')
  execute function public.create_signup_profile();

-- Write: p_results looks like {"backend-core": true, "backend-ai": false} -----------------------
create or replace function public.record_service_checks(p_results jsonb)
returns void
language plpgsql security definer set search_path = '' as $$
declare
  check_time constant timestamptz := now();
begin
  if (select auth.jwt() -> 'app_metadata' ->> 'machine_role') is distinct from 'availability_monitor' then
    raise exception 'Only the availability monitor can record checks' using errcode = '42501';
  end if;

  if jsonb_typeof(p_results) is distinct from 'object' or exists (
    select 1 from jsonb_each(p_results) r where jsonb_typeof(r.value) <> 'boolean'
  ) then
    raise exception 'Expected an object of service name and true / false' using errcode = '22023';
  end if;

  insert into public.service_availability_daily as d (service, day, checks, up_checks, last_check_at)
  select r.key, (check_time at time zone 'Asia/Jerusalem')::date, 1, (r.value::boolean)::integer, check_time
  from jsonb_each_text(p_results) r
  on conflict (service, day) do update
    set checks = d.checks + 1,
        up_checks = d.up_checks + excluded.up_checks,
        last_check_at = excluded.last_check_at
    where date_trunc('minute', d.last_check_at) < date_trunc('minute', excluded.last_check_at);
end;
$$;

comment on function public.record_service_checks(jsonb) is
  'AB#280: adds one check per service. Monitor user only. Only the first check of each minute counts.';
revoke all on function public.record_service_checks(jsonb) from public, anon, authenticated, service_role;
grant execute on function public.record_service_checks(jsonb) to authenticated; -- and see the check inside

-- Monthly report ----------------------------------------------------------------------------------
-- One check is one minute, so checks that failed = minutes of downtime.
-- Minutes in which the monitor did not run are not in the percentage; measured_percent shows how
-- much of the month (up to now) was really measured. A low value means the result proves little.
create or replace view public.service_availability_monthly with (security_invoker = true) as
select
  service,
  date_trunc('month', day)::date as month,
  sum(checks) as measured_minutes,
  sum(checks - up_checks) as downtime_minutes,
  round(100.0 * sum(up_checks) / sum(checks), 2) as availability_percent,
  100.0 * sum(up_checks) / sum(checks) >= 99 as meets_goal,
  round(least(100, 100.0 * sum(checks) / greatest(1, extract(epoch from
    least(now() at time zone 'Asia/Jerusalem', date_trunc('month', day)::timestamp + interval '1 month')
    - date_trunc('month', day)::timestamp) / 60)), 2) as measured_percent
from public.service_availability_daily
where checks > 0
group by service, date_trunc('month', day);

revoke all on table public.service_availability_monthly from public, anon, authenticated, service_role;
grant select on table public.service_availability_monthly to authenticated;

commit;
