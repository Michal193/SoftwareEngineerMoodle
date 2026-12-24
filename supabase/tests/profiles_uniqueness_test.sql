-- Test: the database itself prevents duplicate people in public.profiles (AB#284, US 71).
-- Run in Supabase -> SQL Editor AFTER 004_profiles.sql.
--
-- Why: the CSV import (AB#208/AB#212) checks duplicates in code, but the database is the
-- last line of defence (two imports at the same time, a manual insert, a bug). This test
-- checks that the rules of 004 really hold.
--
-- Result:
--   * "Success. No rows returned"  -> every check passed.
--   * a red error starting with "FAIL n" -> check n failed.
-- The test makes its own made-up users. Everything is rolled back at the end.
--
-- Checks:
--   1. a second signup with the same national ID is refused (unique)
--   2. changing a profile's national ID to one that is taken is refused (unique)
--   3. the same email in another letter case is refused (stored lower case + unique)
--   4. an email that is not lower case cannot be written directly (check)
--   5. a national ID that is not exactly 9 ASCII digits is refused (check), including
--      Arabic-Indic digits, 8 digits and letters

do $$
declare
  a uuid := gen_random_uuid();
  b uuid := gen_random_uuid();
  c uuid := gen_random_uuid();
  bad text;
  refused boolean;
begin
  begin  -- everything in this block is undone by the final raise
    -- two different people (the signup trigger of 004 creates their profiles)
    insert into auth.users (id, email, raw_user_meta_data) values
      (a, 'test.uniq.a.284@example.com', '{"first_name":"Test","last_name":"A","national_id":"900000101"}'),
      (b, 'test.uniq.b.284@example.com', '{"first_name":"Test","last_name":"B","national_id":"900000102"}');

    -- 1: a new signup with A's national ID
    refused := false;
    begin
      insert into auth.users (id, email, raw_user_meta_data) values
        (c, 'test.uniq.c.284@example.com', '{"first_name":"Test","last_name":"C","national_id":"900000101"}');
    exception when unique_violation then refused := true;
    end;
    if not refused then raise exception 'FAIL 1: a second user with the same national ID was created'; end if;

    -- 2: B tries to take A's national ID
    refused := false;
    begin
      update public.profiles set national_id = '900000101' where id = b;
    exception when unique_violation then refused := true;
    end;
    if not refused then raise exception 'FAIL 2: a profile took a national ID that is already used'; end if;

    -- 3: A's email again, in capital letters
    refused := false;
    begin
      insert into auth.users (id, email, raw_user_meta_data) values
        (c, 'TEST.UNIQ.A.284@EXAMPLE.COM', '{"first_name":"Test","last_name":"C","national_id":"900000103"}');
    exception when unique_violation then refused := true;
    end;
    if not refused then raise exception 'FAIL 3: the same email in capital letters made a second profile'; end if;

    -- 4: writing an email that is not lower case
    refused := false;
    begin
      update public.profiles set email = 'Test.Uniq.B.284@example.com' where id = b;
    exception when check_violation then refused := true;
    end;
    if not refused then raise exception 'FAIL 4: an email with capital letters was stored'; end if;

    -- 5: national IDs that are not 9 ASCII digits
    foreach bad in array array['٩٠٠٠٠٠١٠٢', '90000010', '9000001O2', '9000001023', ' 900000102'] loop
      refused := false;
      begin
        update public.profiles set national_id = bad where id = b;
      exception when check_violation then refused := true;
      end;
      if not refused then raise exception 'FAIL 5: the national ID "%" was accepted', bad; end if;
    end loop;

    raise exception 'ALL CHECKS PASSED';  -- undo every test change
  exception when others then
    if sqlerrm <> 'ALL CHECKS PASSED' then raise; end if;
  end;
end $$;
