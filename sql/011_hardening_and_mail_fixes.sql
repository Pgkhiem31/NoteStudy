-- Security & integrity hardening for study mail drafts. Run after 010; safe to run again.
-- Binds ns_mail_drafts.reply_to to an email owned by the same student, matching the composite FK pattern
-- used by ns_files, ns_chunks, ns_study and ns_mail_attachments.
begin;
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'ns_mails_id_user_key') then
        alter table public.ns_mails add constraint ns_mails_id_user_key unique (id, user_id);
    end if;
end $$;

alter table public.ns_mail_drafts drop constraint if exists ns_mail_drafts_reply_to_fkey;

do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'ns_mail_drafts_reply_to_user_fkey') then
        alter table public.ns_mail_drafts
            add constraint ns_mail_drafts_reply_to_user_fkey
            foreign key (reply_to, user_id)
            references public.ns_mails(id, user_id)
            on delete set null (reply_to);
    end if;
end $$;
commit;
