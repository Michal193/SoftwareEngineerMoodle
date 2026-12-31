begin;
update public.profiles set is_2fa_enabled=true where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
select set_config('request.jwt.claims','{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","role":"authenticated","session_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc"}',true);
set local role authenticated;
do $$ begin
  if exists(select from storage.objects) then raise exception 'Password-only token accessed Storage'; end if;
end $$;
reset role;
insert into public.core_verified_email_sessions(user_id,session_id,expires_at)
values('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cccccccc-cccc-4ccc-8ccc-cccccccccccc',now()+interval '5 min');
set local role authenticated;
do $$ begin
  if not exists(select from storage.objects) then raise exception 'Verified token lost existing Storage permission'; end if;
end $$;
reset role;
rollback;
