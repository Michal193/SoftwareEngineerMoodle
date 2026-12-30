-- Only synthetic benchmark accounts. Abort if the isolated bootstrap is absent.
do $$
begin
  if not exists (select from public.moodle_synthetic_test_marker where synthetic_only) then
    raise exception 'Expected the isolated synthetic database';
  end if;
end $$;
insert into auth.users(id, email, raw_user_meta_data)
select ('10000000-0000-4000-8000-' || lpad(to_hex(n), 12, '0'))::uuid,
       'load-' || n || '@example.invalid',
       jsonb_build_object('first_name', 'Synthetic', 'last_name', 'Load', 'national_id', lpad(n::text, 9, '0'))
from generate_series(1, 1000) as series(n);
