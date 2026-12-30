-- Run as database owner in a disposable database with a test auth user.
begin;
do $$
declare
  owner_id uuid := (select id from auth.users limit 1);
begin
  if owner_id is null then raise exception 'Test user required'; end if;
  perform set_config('request.jwt.claim.sub', owner_id::text, true);
end $$;

set local role authenticated;
insert into public.ai_summaries(source_text, summary, detail_level)
values ('test-source-131', 'result', 'short');
do $$
begin
  begin
    insert into public.ai_summaries(user_id, source_text, summary, detail_level)
    values (gen_random_uuid(), 'source', 'result', 'short');
    raise exception 'Owner override allowed';
  exception when insufficient_privilege then null;
  end;
  begin
    perform * from public.ai_summaries;
    raise exception 'Raw source readable';
  exception when insufficient_privilege then null;
  end;
  begin
    insert into public.ai_summaries(source_text, summary, detail_level)
    values ('source', ' ', 'short');
    raise exception 'Blank summary accepted';
  exception when check_violation then null;
  end;
end $$;
reset role;
do $$
begin
  if not exists (select from public.ai_summaries where user_id = auth.uid()
      and source_text = 'test-source-131' and summary = 'result' and created_at is not null)
  then raise exception 'Generation missing'; end if;
  if has_column_privilege('anon', 'public.ai_summaries', 'summary', 'insert')
  then raise exception 'Anonymous insert allowed'; end if;
end $$;
rollback;
