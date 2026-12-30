-- Only run in the guarded synthetic database.
do $$
begin
  if (select count(*) from public.profiles
       where (email,role,status) in (
       ('student@example.invalid','student','active'),
       ('matrix-lecturer@example.invalid','lecturer','active'),
       ('matrix-assistant@example.invalid','teaching_assistant','active'),
       ('matrix-admin@example.invalid','admin','active'),
       ('matrix-blocked@example.invalid','student','blocked'))) <> 5
  then raise exception 'Synthetic QA role matrix mismatch';
  end if;
  if (select count(*) from public.profiles p join auth.users u on p.id=u.id
      where p.email=u.email and p.email in ('student@example.invalid','matrix-lecturer@example.invalid',
      'matrix-assistant@example.invalid','matrix-admin@example.invalid','matrix-blocked@example.invalid')) <> 5
  then raise exception 'Auth/profile fixture mismatch';
  end if;
end $$;
