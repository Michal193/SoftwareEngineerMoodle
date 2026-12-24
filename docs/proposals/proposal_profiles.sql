-- ⚠️ הוחלף (20/12/2026): הטבלה בפועל היא supabase/004_profiles.sql של עדי, שהורצה ב-Supabase ב-02/12.
-- הקובץ נשאר לתיעוד ההיסטוריה בלבד. לא להריץ.
-- הצעה לדיון (שירה + מיכל, 02/12/2026) – לא הורץ ב-Supabase. נמצא ב-docs/proposals כהצעה בלבד, לא כמיגרציה.
-- נכון ל-02/12 אין בשום ענף טבלת משתמשים/פרופילים (רק infra_checks ומיגרציות של צוותים אחרים).
-- יש להחליט מי הבעלים של המיגרציה (מוצע: עדי, משימה 220) ולמספר אותה לפי הסדר ב-supabase/.

create table if not exists public.profiles (
  id            uuid primary key references auth.users(id) on delete cascade,  -- הקישור ל-Auth
  national_id   char(9) unique,              -- ⏳ NOT NULL? הטופס להרשמה עצמית (218) לא כולל ת"ז
  first_name    text not null check (length(trim(first_name)) between 1 and 50),
  last_name     text not null check (length(trim(last_name))  between 1 and 50),
  email         text not null unique,        -- עותק של auth.users.email (המייל האקדמי); ההתחברות עם המייל
  mobile_phone  text,                        -- אופציונלי; המשתמשת יכולה לעדכן
  role          text not null default 'student'
                check (role in ('student','lecturer','teaching_assistant','admin')),  -- ⏳ לאישור יעל (237)
  status        text not null default 'active'
                check (status in ('active','blocked')),   -- לחסימת משתמש (209/215)
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint national_id_digits check (national_id is null or national_id ~ '^[0-9]{9}$')
);

-- full_name לתצוגה בלבד, בלי עמודה כפולה
create or replace view public.profiles_display as
  select id, first_name || ' ' || last_name as full_name, email, role, status
  from public.profiles;

-- RLS: משתמשת רואה רק את הפרופיל שלה; עדכון ישיר רק של הנייד.
-- פעולות של אדמין (ייבוא, חסימה, שינוי תפקיד) רק דרך backend-core עם service_role (המפתח רק ב-.env של השרת).
alter table public.profiles enable row level security;

create policy profiles_select_own on public.profiles
  for select to authenticated using (auth.uid() = id);

create policy profiles_update_own on public.profiles
  for update to authenticated using (auth.uid() = id) with check (auth.uid() = id);

revoke update on public.profiles from authenticated;
grant  update (mobile_phone, updated_at) on public.profiles to authenticated;  -- הגבלה ברמת העמודה

-- תיעוד שינויים: עוד לא קיים. יתוכנן במשימות 206/213 של מיכל (סיפור 84),
-- כנראה טבלת audit_log + trigger על update ב-profiles.
