-- Study mailbox, sending: AI-written drafts that the student edits, approves and then sends through Gmail.
-- Design from WorkSpaceAI's email assistant (F3): explicit approval, a SHA-256 digest that locks the approved
-- content, one send per draft, no scheduled sending. Run after 007; safe to run again.
begin;
-- Whether the connected Gmail also granted gmail.send; mailboxes connected before this file can only read.
alter table public.ns_mail_accounts add column if not exists can_send boolean not null default false;

create table if not exists public.ns_mail_drafts (
    id bigint generated always as identity primary key,
    user_id uuid not null default auth.uid() references public.ns_mail_accounts(user_id) on delete cascade,
    reply_to bigint references public.ns_mails(id) on delete set null,
    recipients text[] not null default '{}',
    subject text not null default '',
    body text not null default '',
    instruction text not null default '',
    warnings text[] not null default '{}',
    -- draft -> approved -> sending -> sent | failed | unknown. "unknown": Google did not answer, so the mail
    -- may or may not have left; it is never sent again automatically.
    status text not null default 'draft' check (status in ('draft', 'approved', 'sending', 'sent', 'failed', 'unknown')),
    digest text,
    error text not null default '',
    gmail_id text,
    sent_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists ns_mail_drafts_recent_idx on public.ns_mail_drafts (user_id, updated_at desc);

alter table public.ns_mail_drafts enable row level security;
revoke all on public.ns_mail_drafts from public, anon, authenticated;
grant select, insert, update, delete on public.ns_mail_drafts to authenticated;
drop policy if exists own_rows on public.ns_mail_drafts;
create policy own_rows on public.ns_mail_drafts for all to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
revoke all on sequence public.ns_mail_drafts_id_seq from public, anon;
grant usage on sequence public.ns_mail_drafts_id_seq to authenticated;

drop trigger if exists ns_touch_mail_draft on public.ns_mail_drafts;
create trigger ns_touch_mail_draft before update on public.ns_mail_drafts
for each row execute function notestudy_private.touch_row();
commit;
