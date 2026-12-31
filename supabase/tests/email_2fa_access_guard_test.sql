-- Synthetic-only test of the session assurance predicate, restrictive RLS,
-- encrypted pending-token storage and the proposed PostgREST guard.
begin;
do $$
begin
    if (select enabled from public.core_email_2fa_rollout where singleton) then
        raise exception 'Email 2FA rollout must remain disabled by default';
    end if;
end $$;
select set_config('test.otp_user',(select id::text from public.profiles where status='active' limit 1),true);
update public.profiles set is_2fa_enabled=true where id=current_setting('test.otp_user')::uuid;
insert into public.core_pending_email_sessions(user_id,challenge_hash,encrypted_token,expires_at)
values(current_setting('test.otp_user')::uuid,repeat('a',64),
       extensions.pgp_sym_encrypt('synthetic-token','synthetic-only-key-12345678901234567890','cipher-algo=aes256'),
       now()+interval '5 min');
do $$
declare token text;
begin
    select extensions.pgp_sym_decrypt(encrypted_token,'synthetic-only-key-12345678901234567890')
      into token from public.core_pending_email_sessions where user_id=current_setting('test.otp_user')::uuid;
    if token is distinct from 'synthetic-token' then raise exception 'Encrypted token round trip failed'; end if;
end $$;
select set_config('request.jwt.claims',jsonb_build_object('sub',current_setting('test.otp_user'),'role','authenticated','session_id','11111111-1111-4111-8111-111111111111')::text,true);
set local role authenticated;
do $$
begin
    if public.core_session_allowed() or public.core_email_2fa_satisfied() then
        raise exception 'Password-only session must be denied';
    end if;
    if exists (select from public.profiles where id=auth.uid()) then
        raise exception 'Password-only token can read profile through RLS';
    end if;
    begin
        perform public.core_require_email_2fa();
        raise exception 'Pre-request function failed to reject password-only token';
    exception when insufficient_privilege then null;
    end;
end $$;
reset role;
insert into public.core_verified_email_sessions(user_id,session_id,expires_at)
values(current_setting('test.otp_user')::uuid,'11111111-1111-4111-8111-111111111111',now()+interval '5 min');
set local role authenticated;
do $$
begin
    if not public.core_session_allowed() or not public.core_email_2fa_satisfied() then
        raise exception 'Verified session rejected';
    end if;
    if not exists (select from public.profiles where id=auth.uid()) then
        raise exception 'Verified session must preserve ordinary profile access';
    end if;
    perform public.core_require_email_2fa();
end $$;
reset role;
select set_config('request.jwt.claims',jsonb_build_object('sub',current_setting('test.otp_user'),'role','authenticated','session_id','22222222-2222-4222-8222-222222222222')::text,true);
set local role authenticated;
do $$ begin
  if public.core_session_allowed() then raise exception 'A different session bypassed 2FA'; end if;
end $$;
reset role;
rollback;
