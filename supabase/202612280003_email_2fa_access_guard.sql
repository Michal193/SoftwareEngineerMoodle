-- Candidate access guard for cross-service review. Does not change any database
-- role configuration and does not activate enrollment.
begin;
-- Restrictive policies MUST NOT grant extra access to users who have no profile
-- (e.g., the existing course material uploader); they only add a 2FA condition.
create or replace function public.core_email_2fa_satisfied()
returns boolean language sql stable security definer set search_path = '' as $$
    select auth.uid() is not null and (
        not exists (select from public.profiles p where p.id=auth.uid() and p.is_2fa_enabled)
        or exists (
            select from public.core_verified_email_sessions v
            where v.user_id=auth.uid()
              and v.session_id::text=(auth.jwt()->>'session_id')
              and v.expires_at>now()
        )
    )
$$;
revoke all on function public.core_email_2fa_satisfied() from public,anon,service_role;
grant execute on function public.core_email_2fa_satisfied() to authenticated;

-- Additional protection for RLS-backed data (including Storage and Realtime).
-- Existing permissive policies remain authoritative for ordinary authorization.
do $$
declare item record;
begin
    for item in select n.nspname schema_name, c.relname table_name
      from pg_class c join pg_namespace n on n.oid=c.relnamespace
      where c.relkind in ('r','p') and c.relrowsecurity
        and (n.nspname='public' or (n.nspname='storage' and c.relname in ('objects','buckets')))
    loop
        execute format('drop policy if exists core_email_2fa_required on %I.%I',
                       item.schema_name,item.table_name);
        execute format('create policy core_email_2fa_required on %I.%I as restrictive for all to authenticated using ((select public.core_email_2fa_satisfied())) with check ((select public.core_email_2fa_satisfied()))',
                       item.schema_name,item.table_name);
    end loop;
end $$;

-- A PostgREST pre-request hook can cover non-RLS and SECURITY DEFINER RPC paths.
-- Installation into authenticator's existing pgrst.db_pre_request setting requires
-- an explicit team review; compose it with any existing pre-request hook.
create or replace function public.core_require_email_2fa()
returns void language plpgsql security invoker set search_path = '' as $$
begin
    if auth.role()='authenticated' and not public.core_email_2fa_satisfied() then
        raise exception using errcode='42501', message='Second factor required';
    end if;
end $$;
revoke all on function public.core_require_email_2fa() from public;
grant execute on function public.core_require_email_2fa() to authenticated,anon,service_role;
commit;
