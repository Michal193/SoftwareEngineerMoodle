-- AB#247 (US 106): one account status, 'active' / 'inactive', in the existing profiles.status.
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql and 202612160001_audit_log.sql,
-- and BEFORE deploying the backend-core version that writes 'inactive'. Safe to re-run.
--
-- This extends the blocking of AB#209/#215. It does not add a second column or mechanism:
--   * 'inactive' replaces 'blocked'. Existing blocked accounts become 'inactive'
--     (Michal's audit trigger records that change, with no actor).
--   * 'blocked' stays a legal value for now, only because SQL tests of other teams still
--     write it. Every access check in the project asks for status = 'active', so both
--     values deny access in the same way. Backend-core never writes 'blocked' any more.
--   * The default stays 'active', and the signup trigger still creates active accounts.
-- Only the status changes: no user data is deleted.
begin;

alter table public.profiles drop constraint if exists profiles_status_check;
alter table public.profiles add constraint profiles_status_check
  check (status in ('active', 'inactive', 'blocked'));

update public.profiles set status = 'inactive' where status = 'blocked';

commit;
