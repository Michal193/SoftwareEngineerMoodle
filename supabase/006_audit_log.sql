-- AB#206 (US 84): audit log of profile edits and account status changes.
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql (Adi). Safe to re-run.
--
-- What is recorded, for every UPDATE of public.profiles that really changes something:
--   when (created_at), who did it (actor_id + actor_role), what (action + changes),
--   and on whose account (target_user_id).
--   action = 'status_change'  when status changed (e.g. active -> blocked, AB#209)
--   action = 'profile_update' for any other field (e.g. mobile_phone, AB#207)
--
-- Why a database trigger and not a call from the Python code:
--   * every change is logged, whatever path made it (profile screen, admin, SQL Editor),
--     and nobody has to remember to call a log function;
--   * the log is written in the same transaction as the change: no change without a log row;
--   * Adi's and Shira's code does not need to change.
--
-- Protection (US 84: "read-only, no delete through the regular interface"):
--   * RLS on, no policies, and no grants to anon / authenticated: users can neither read
--     nor write the log through the API.
--   * Even the backend (service_role) cannot UPDATE, DELETE or TRUNCATE rows.
--   * Only the trigger function (security definer) inserts.
--   Reading the log for admins (AB#213, after RBAC AB#240) is still open.

create table if not exists public.audit_log (
  id             bigint generated always as identity primary key,
  created_at     timestamptz not null default now(),
  actor_id       uuid,          -- auth.uid() of who made the change; null = server / SQL Editor
  actor_role     text not null, -- authenticated, service_role or the database user
  action         text not null check (action in ('profile_update', 'status_change')),
  target_user_id uuid not null, -- no foreign key on purpose: the log must survive a deleted user
  changes        jsonb not null -- {"field": {"old": ..., "new": ...}} for changed fields only
);

comment on table public.audit_log is 'Append-only audit log of profile edits and status changes (US 84 / AB#206).';

create index if not exists audit_log_target_idx on public.audit_log (target_user_id, created_at desc);

alter table public.audit_log enable row level security;
revoke all on table public.audit_log from public, anon, authenticated;
revoke update, delete, truncate on table public.audit_log from service_role;

create or replace function public.log_profile_change()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  changed jsonb := '{}'::jsonb;
  field text;
begin
  -- updated_at changes on every update, so it is not a "change" worth logging
  foreach field in array array['first_name', 'last_name', 'national_id', 'email',
                               'mobile_phone', 'role', 'status'] loop
    if (to_jsonb(old) -> field) is distinct from (to_jsonb(new) -> field) then
      changed := changed || jsonb_build_object(field,
        jsonb_build_object('old', to_jsonb(old) -> field, 'new', to_jsonb(new) -> field));
    end if;
  end loop;

  if changed <> '{}'::jsonb then
    insert into public.audit_log (actor_id, actor_role, action, target_user_id, changes)
    values (auth.uid(), coalesce(auth.role(), current_user),
            case when changed ? 'status' then 'status_change' else 'profile_update' end,
            new.id, changed);
  end if;
  return new;
end;
$$;
revoke all on function public.log_profile_change() from public, anon, authenticated;

drop trigger if exists profiles_audit_log on public.profiles;
create trigger profiles_audit_log after update on public.profiles
  for each row execute function public.log_profile_change();
