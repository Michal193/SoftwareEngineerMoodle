-- AB#283 (US 84): one shared security log. Unauthorized access (401 / 403) is written to the
-- same public.audit_log as profile edits and status changes (AB#206), instead of a second
-- table. Agreed with Yael (23/12): her middleware (#251) catches every 401 and 403 after the
-- answer was sent, and its data layer calls the function below. This file is the table side.
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql, 202612160001_audit_log.sql and
-- 202612190001_audit_log_admin_read.sql. Safe to re-run.
--
-- Changes to public.audit_log:
--   * new action 'unauthorized_access'
--   * new columns path and method (filled only for unauthorized_access)
--   * target_user_id may be empty, but ONLY for unauthorized_access (a 401 has no user);
--     profile_update / status_change still always name the account they are about.
--
-- public.log_unauthorized_access(p_status, p_path, p_method):
--   * WHO comes from the caller's token (auth.uid()), never from a parameter, so nobody can
--     write an attempt in someone else's name. A 401 has no user: actor_id stays empty.
--   * callable by anon (401: no user) and authenticated (403). Not by service_role.
--   * only a path, never a query string (no "?"), so tokens in a URL can never land in the log.
--   * rate limits: at most 30 rows per user per minute, and at most 60 rows per minute for
--     all calls without a user together. Over the limit -> nothing is written (returns false).
--   * the table itself stays locked for every role. Admins read the rows with read_audit_log().
--
-- Known limitation (review by Shira, 23/12): a call WITHOUT a user (401) cannot be checked.
-- Anyone with the public anon key can write a fake 401 with any path, and a flood of fake
-- calls can use up the shared limit of 60 per minute and hide real 401s in that minute.
-- So these rows are marked changes.identity_verified = false, and they are a hint, not proof.
-- Rows WITH a user have identity_verified = true: WHO comes from her token.
-- identity_verified says only who called, NOT that a 403 really happened (review: Esther,
-- 27/12): a signed-in user can call the function herself and log a fake 403 - but only
-- about herself (never someone else), and at most 30 a minute. The database cannot see
-- the HTTP answer; that the 403 really happened is known only to the caller, Yael's
-- middleware (#251), which calls the function only after it sent a real 401/403.
-- To make 401s trustworthy,
-- the server would need its own trusted identity to call this function (future work).

alter table public.audit_log add column if not exists path text;
alter table public.audit_log add column if not exists method text;
alter table public.audit_log alter column target_user_id drop not null;

alter table public.audit_log drop constraint if exists audit_log_action_check;
alter table public.audit_log add constraint audit_log_action_check
  check (action in ('profile_update', 'status_change', 'unauthorized_access'));

alter table public.audit_log drop constraint if exists audit_log_shape_check;
alter table public.audit_log add constraint audit_log_shape_check check (
  case when action = 'unauthorized_access'
       then path is not null and method is not null
       else target_user_id is not null and path is null and method is null
  end);

create index if not exists audit_log_action_time_idx on public.audit_log (action, created_at desc);

create or replace function public.log_unauthorized_access(
  p_status integer,
  p_path   text,
  p_method text
)
returns boolean
language plpgsql volatile security definer set search_path = ''
as $$
declare
  uid uuid := (select auth.uid());
  -- session_user, not current_user: inside a security definer function current_user is the
  -- function's owner (postgres), not the caller. Same rule as log_profile_change (AB#206).
  who text := coalesce((select auth.role()), nullif(current_setting('role'), 'none'), session_user);
  user_role text;
begin
  if p_status not in (401, 403)
     or p_path is null or length(p_path) > 200 or left(p_path, 1) <> '/' or position('?' in p_path) > 0
     or upper(coalesce(p_method, '')) not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS') then
    raise exception 'Invalid access attempt details' using errcode = '22023';
  end if;

  -- rate limits, so nobody can fill the log.
  -- The lock makes "count, then insert" atomic per user (and for all calls without a user
  -- together), so parallel calls cannot slip past the limit. It is released at commit.
  perform pg_advisory_xact_lock(hashtext('audit_log_unauthorized:' || coalesce(uid::text, 'anon')));
  if uid is not null then
    if (select count(*) from public.audit_log
        where action = 'unauthorized_access' and actor_id = uid
          and created_at > now() - interval '1 minute') >= 30 then
      return false;
    end if;
    select p.role into user_role from public.profiles p where p.id = uid;
  elsif (select count(*) from public.audit_log
         where action = 'unauthorized_access' and actor_id is null
           and created_at > now() - interval '1 minute') >= 60 then
    return false;
  end if;

  insert into public.audit_log (actor_id, actor_role, action, target_user_id, path, method, changes)
  values (uid, who, 'unauthorized_access', uid, p_path, upper(p_method),
          jsonb_build_object('status', p_status, 'user_role', coalesce(user_role, 'none'),
                             'identity_verified', uid is not null));
  return true;
end;
$$;

comment on function public.log_unauthorized_access(integer, text, text) is
  'AB#283: writes a 401/403 to audit_log. Who = the caller''s token (auth.uid()), never a parameter.';

revoke all on function public.log_unauthorized_access(integer, text, text) from public, service_role;
grant execute on function public.log_unauthorized_access(integer, text, text) to anon, authenticated;
