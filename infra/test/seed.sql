-- Reserved synthetic test account; never a real email or government ID.
insert into auth.users(id,email,raw_user_meta_data) values
 ('11111111-1111-4111-8111-111111111111','student@example.invalid',
  '{"first_name":"Synthetic","last_name":"Student","national_id":"000000018"}');

-- Extra fixtures for the Core acceptance matrix, for the isolated test DB only.
insert into auth.users(id,email,raw_user_meta_data) values
 ('90000000-0000-4000-8000-000000000001','matrix-lecturer@example.invalid',
  '{"first_name":"Synthetic","last_name":"Lecturer","national_id":"000000067"}'),
 ('90000000-0000-4000-8000-000000000002','matrix-assistant@example.invalid',
  '{"first_name":"Synthetic","last_name":"Assistant","national_id":"000000075"}'),
 ('90000000-0000-4000-8000-000000000003','matrix-admin@example.invalid',
  '{"first_name":"Synthetic","last_name":"Admin","national_id":"000000083"}'),
 ('90000000-0000-4000-8000-000000000004','matrix-blocked@example.invalid',
  '{"first_name":"Synthetic","last_name":"Blocked","national_id":"000000091"}');

update public.profiles
set role = case email when 'matrix-lecturer@example.invalid' then 'lecturer'
                      when 'matrix-assistant@example.invalid' then 'teaching_assistant'
                      else 'admin' end
where email in ('matrix-lecturer@example.invalid','matrix-assistant@example.invalid','matrix-admin@example.invalid');

update public.profiles set status = 'blocked' where email = 'matrix-blocked@example.invalid';
