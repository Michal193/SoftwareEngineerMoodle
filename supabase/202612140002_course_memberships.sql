-- Course IDs match the IDs used by the Courses materials service.
-- Membership rows are provisioned by the project administrator.
begin;

create table if not exists public.course_catalog (
  id text primary key check (length(btrim(id)) between 1 and 100),
  title text not null check (length(btrim(title)) between 1 and 200)
);

create table if not exists public.course_memberships (
  course_id text not null references public.course_catalog(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  role text not null check (role in ('student', 'lecturer', 'teaching_assistant')),
  primary key (course_id, user_id)
);
create index if not exists course_memberships_user_id_idx on public.course_memberships (user_id);

alter table public.course_catalog enable row level security;
alter table public.course_memberships enable row level security;
revoke all on public.course_catalog, public.course_memberships from public, anon, authenticated;
grant select on public.course_catalog, public.course_memberships to authenticated;

drop policy if exists course_memberships_read_own on public.course_memberships;
create policy course_memberships_read_own on public.course_memberships
  for select to authenticated using (
    user_id = (select auth.uid())
    and exists (
      select 1 from public.profiles p
      where p.id = (select auth.uid()) and p.status = 'active'
    )
  );

drop policy if exists course_catalog_read_enrolled on public.course_catalog;
create policy course_catalog_read_enrolled on public.course_catalog
  for select to authenticated using (
    exists (
      select 1 from public.course_memberships m
      where m.course_id = course_catalog.id and m.user_id = (select auth.uid())
    )
  );

commit;
