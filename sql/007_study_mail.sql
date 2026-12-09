-- Study mailbox: the Gmail a student connects and the school mail read from it. Run after 004; safe to run again.
begin;
create table if not exists public.ns_mail_accounts (
    user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
    email text not null,
    refresh_token text not null,
    senders text[] not null default '{}',
    synced_at timestamptz,
    created_at timestamptz not null default now()
);

create table if not exists public.ns_mails (
    id bigint generated always as identity primary key,
    user_id uuid not null default auth.uid() references public.ns_mail_accounts(user_id) on delete cascade,
    gmail_id text not null,
    sender text not null,
    subject text not null,
    sent_at timestamptz not null,
    body text not null,
    attachments text[] not null default '{}',
    category text not null check (category in ('lms', 'teacher', 'school', 'other')),
    course text not null default '',
    summary text not null default '',
    tasks jsonb not null default '[]',
    unique (user_id, gmail_id)
);
create index if not exists ns_mails_recent_idx on public.ns_mails (user_id, sent_at desc);

alter table public.ns_mail_accounts enable row level security;
alter table public.ns_mails enable row level security;
revoke all on public.ns_mail_accounts, public.ns_mails from public, anon, authenticated;
grant select, insert, update, delete on public.ns_mail_accounts to authenticated;
grant select, insert, update, delete on public.ns_mails to authenticated;
drop policy if exists own_rows on public.ns_mail_accounts;
create policy own_rows on public.ns_mail_accounts for all to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists own_rows on public.ns_mails;
create policy own_rows on public.ns_mails for all to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
revoke all on sequence public.ns_mails_id_seq from public, anon;
grant usage on sequence public.ns_mails_id_seq to authenticated;
commit;
