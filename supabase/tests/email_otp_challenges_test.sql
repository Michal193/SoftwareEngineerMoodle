-- Synthetic test only, rolled back; verifies no browser-facing grants.
begin;
do $$
declare role_name text;
begin
    foreach role_name in array array['anon', 'authenticated', 'service_role'] loop
        if has_table_privilege(role_name, 'public.email_otp_challenges', 'SELECT, INSERT, UPDATE, DELETE') then
            raise exception 'OTP challenges accessible to %', role_name;
        end if;
    end loop;
    if not exists (select from pg_class where oid='public.email_otp_challenges'::regclass and relrowsecurity) then
        raise exception 'OTP challenges must have RLS';
    end if;
end $$;
insert into public.email_otp_challenges(user_id,purpose,email,challenge_hash,binding_hash,code_hash,expires_at,sent_at)
select id,'login',email,repeat('a',64),repeat('b',64),repeat('c',64),now()+interval '5 min',now()
from public.profiles limit 1;
do $$
begin
    if not exists (select from public.email_otp_challenges where attempts=0 and not consumed) then
        raise exception 'Default challenge state incorrect';
    end if;
    begin
        update public.email_otp_challenges set attempts=6;
        raise exception 'Attempt limit constraint missing';
    exception when check_violation then null;
    end;
end $$;
rollback;
