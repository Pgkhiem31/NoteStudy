-- Study mailbox, sending: files attached to a draft. They are part of what the student approves: the draft's
-- digest covers each file's name and SHA-256, so a file added or removed after approval blocks the send.
-- Files live in the row (bytea, at most 10 MB per draft), so deleting a draft or disconnecting Gmail removes
-- them through the cascades below. Run after 009; safe to run again.
begin;
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'ns_mail_drafts_id_user_key') then
        alter table public.ns_mail_drafts add constraint ns_mail_drafts_id_user_key unique (id, user_id);
    end if;
end $$;

create table if not exists public.ns_mail_attachments (
    id bigint generated always as identity primary key,
    user_id uuid not null default auth.uid() references public.ns_mail_accounts(user_id) on delete cascade,
    draft_id bigint not null,
    name text not null check (char_length(name) between 1 and 120),
    mime text not null default 'application/octet-stream',
    size integer not null check (size between 1 and 10485760),
    sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
    content bytea not null,
    created_at timestamptz not null default now(),
    -- The file belongs to a draft of the same student: another student's draft id is refused.
    foreign key (draft_id, user_id) references public.ns_mail_drafts(id, user_id) on delete cascade
);
create index if not exists ns_mail_attachments_draft_idx on public.ns_mail_attachments (draft_id);

alter table public.ns_mail_attachments enable row level security;
revoke all on public.ns_mail_attachments from public, anon, authenticated;
grant select, insert, delete on public.ns_mail_attachments to authenticated;
drop policy if exists own_rows on public.ns_mail_attachments;
create policy own_rows on public.ns_mail_attachments for all to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
revoke all on sequence public.ns_mail_attachments_id_seq from public, anon;
grant usage on sequence public.ns_mail_attachments_id_seq to authenticated;
commit;
