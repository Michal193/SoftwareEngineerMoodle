-- AB#213 (US 84): an active admin can READ the audit log. Nobody else can read it,
-- and nobody (admins included) can change it.
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql and 202612160001_audit_log.sql.
-- Safe to re-run.
--
-- How it works ("a clerk at a window"):
--   public.audit_log stays locked for every role (see 202612160001). Instead of opening
--   the table, this file adds ONE function, public.read_audit_log(). It runs as its owner
--   (security definer), so it can read the table, but before it returns anything it checks
--   WHO is calling: auth.uid() must have a row in public.profiles with role = 'admin'
--   and status = 'active'. Anyone else gets error 42501 (PostgREST answers 403).
--   The backend calls it with the admin's own access token, never with service_role.
--
--   p_limit  : how many rows (newest first). Default 100, at most 500.
--   p_before : paging. Pass the smallest id you already have to get older rows.
--   p_target : optional, only the rows about one user.

create or replace function public.read_audit_log(
  p_limit  integer default 100,
  p_before bigint  default null,
  p_target uuid    default null
)
returns setof public.audit_log
language plpgsql stable security definer set search_path = ''
as $$
begin
  if not exists (
    select 1 from public.profiles p
    where p.id = (select auth.uid()) and p.role = 'admin' and p.status = 'active'
  ) then
    raise exception 'Only an active admin can read the audit log' using errcode = '42501';
  end if;

  return query
    select a.* from public.audit_log a
    where (p_before is null or a.id < p_before)
      and (p_target is null or a.target_user_id = p_target)
    order by a.id desc
    limit least(greatest(coalesce(p_limit, 100), 1), 500);
end;
$$;

comment on function public.read_audit_log(integer, bigint, uuid) is
  'AB#213: the only way to read public.audit_log. Active admins only (checked inside).';

-- Only signed-in users may even call it (and inside, only admins get rows).
revoke all on function public.read_audit_log(integer, bigint, uuid) from public, anon, service_role;
grant execute on function public.read_audit_log(integer, bigint, uuid) to authenticated;
