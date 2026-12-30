-- AB#244/243/252: server-only challenge records; this migration does NOT activate 2FA.
begin;
create table if not exists public.email_otp_challenges (
    user_id uuid not null references public.profiles(id) on delete cascade,
    purpose text not null check (purpose in ('enrollment', 'login')),
    email text not null,
    challenge_hash text not null unique check (challenge_hash ~ '^[0-9a-f]{64}$'),
    binding_hash text not null check (binding_hash ~ '^[0-9a-f]{64}$'),
    code_hash text not null check (code_hash ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz not null,
    sent_at timestamptz not null,
    attempts integer not null default 0 check (attempts between 0 and 5),
    consumed boolean not null default false,
    primary key (user_id, purpose)
);
alter table public.email_otp_challenges enable row level security;
revoke all on public.email_otp_challenges from public, anon, authenticated, service_role;
commit;
