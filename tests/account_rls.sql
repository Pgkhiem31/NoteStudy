-- Run in a disposable Supabase database after sql/004 through sql/011.
begin;
insert into auth.users (id, email, raw_user_meta_data) values
    ('00000000-0000-4000-8000-000000000001', 'ns-owner@example.invalid', '{"full_name":"Owner"}'),
    ('00000000-0000-4000-8000-000000000002', 'ns-other@example.invalid', '{"full_name":"Other"}');

set local role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-000000000001', true);
insert into public.ns_notes (id, name) values ('10000000-0000-4000-8000-000000000001', 'Private note');
insert into public.ns_files (id, note_id, doc_id, filename, embedding_model, status, attempt)
values ('20000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
        repeat('a', 64), 'Private.pdf', 'test-model', 'indexing', '30000000-0000-4000-8000-000000000001');
insert into public.ns_exchanges (note_id, question, provider, answer)
values ('10000000-0000-4000-8000-000000000001', 'Private question', 'gemini', '{"answer":"Private answer"}');
insert into public.ns_study (note_id, kind, result)
values ('10000000-0000-4000-8000-000000000001', 'quiz', '{"kind":"quiz","title":"Private quiz"}');
insert into public.ns_mail_accounts (email, refresh_token, senders, can_send)
values ('owner@example.invalid', 'secret-refresh-token', array['edu.vn'], true);
insert into public.ns_mails (gmail_id, sender, subject, sent_at, body, category, summary)
values ('gmail-owner-1', 'gv@edu.vn', 'Private mail', now(), 'Body', 'teacher', 'Summary');
insert into public.ns_mail_drafts (reply_to, recipients, subject, body)
select id, array['gv@edu.vn'], 'Re: Private mail', 'Draft body' from public.ns_mails where gmail_id = 'gmail-owner-1';
insert into public.ns_mail_attachments (draft_id, name, mime, size, sha256, content)
select id, 'report.pdf', 'application/pdf', 4, repeat('b', 64), E'\\x25504446'::bytea
from public.ns_mail_drafts where subject = 'Re: Private mail';
insert into storage.objects (bucket_id, name)
values ('notestudy-documents', '00000000-0000-4000-8000-000000000001/10000000-0000-4000-8000-000000000001/test.pdf');

do $$
declare doc_count integer;
begin
    if not exists (select 1 from public.profiles where display_name = 'Owner') then
        raise exception 'Owner profile was not created';
    end if;
    perform public.ns_stage_chunks(
        '10000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001',
        repeat('a', 64), 'test-model',
        jsonb_build_array(jsonb_build_object('chunk_id', 'test', 'page_number', 1, 'page_end', 1,
            'chunk_index', 0, 'chunk_strategy', 'recursive', 'content', 'Private content',
            'term_freqs', '{"private":1}'::jsonb, 'doc_len', 1,
            'embedding', '[' || '1,' || repeat('0,', 1534) || '0]')), true);
    select count(*) into doc_count from public.ns_finish_index(
        '10000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001',
        repeat('a', 64), 'Private.pdf', null, array['test'], 1, '{}', 'test-format', 'test-model');
    if doc_count <> 1 then raise exception 'Index commit did not return the owned file'; end if;
    if (select count(*) from public.ns_list_chunks('10000000-0000-4000-8000-000000000001',
        'test-model', repeat('a', 64), null, array['test'], 10, 0)) <> 1 then
        raise exception 'Owner could not read the indexed chunk';
    end if;
    if (select count(*) from public.ns_search_vector('10000000-0000-4000-8000-000000000001', 'test-model',
        ('[' || '1,' || repeat('0,', 1534) || '0]')::extensions.vector, 4, null, null, null)) <> 1 then
        raise exception 'Owner could not search the vector';
    end if;
    begin
        delete from public.ns_notes where id = '10000000-0000-4000-8000-000000000001';
        raise exception 'Note deletion stranded a storage object';
    exception when foreign_key_violation then null;
    end;
end $$;

select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-000000000002', true);
insert into public.ns_notes (name) values ('Other note');
insert into public.ns_mail_accounts (email, refresh_token, senders, can_send)
values ('other@example.invalid', 'other-token', array['edu.vn'], false);
do $$
begin
    if exists (select 1 from public.ns_notes where id = '10000000-0000-4000-8000-000000000001')
       or exists (select 1 from public.ns_files) or exists (select 1 from public.ns_chunks)
       or exists (select 1 from public.ns_exchanges)
       or exists (select 1 from public.ns_study)
       or exists (select 1 from public.ns_mail_accounts where email = 'owner@example.invalid')
       or exists (select 1 from public.ns_mails)
       or exists (select 1 from public.ns_mail_drafts)
       or exists (select 1 from public.ns_mail_attachments)
       or exists (select 1 from public.profiles where display_name = 'Owner')
       or exists (select 1 from storage.objects where bucket_id = 'notestudy-documents')
       or exists (select 1 from public.ns_list_chunks('10000000-0000-4000-8000-000000000001',
           'test-model', null, null, null, 10, 0)) then
        raise exception 'Another account could read private data';
    end if;
    update public.ns_notes set name = 'Changed' where id = '10000000-0000-4000-8000-000000000001';
    if found then raise exception 'Another account could update the note'; end if;
    delete from public.ns_notes where id = '10000000-0000-4000-8000-000000000001';
    if found then raise exception 'Another account could delete the note'; end if;
    begin
        insert into public.ns_exchanges (note_id, question, provider, answer)
        values ('10000000-0000-4000-8000-000000000001', 'Bad association', 'gemini', '{}');
        raise exception 'Another account attached a conversation to the private note';
    exception when foreign_key_violation then null;
    end;
    begin
        insert into public.ns_study (note_id, kind, result)
        values ('10000000-0000-4000-8000-000000000001', 'quiz', '{}');
        raise exception 'Another account attached study material to the private note';
    exception when foreign_key_violation then null;
    end;
    begin
        insert into public.ns_mail_drafts (reply_to, recipients, subject, body)
        values (1, array['gv@edu.vn'], 'Cross-user reply', 'Bad');
        raise exception 'Another account attached a draft reply to a foreign email';
    exception when foreign_key_violation then null;
    end;
    begin
        insert into public.ns_mail_attachments (draft_id, name, mime, size, sha256, content)
        values (1, 'bad.pdf', 'application/pdf', 1, repeat('c', 64), E'\\x00'::bytea);
        raise exception 'Another account attached a file to a foreign draft';
    exception when foreign_key_violation then null;
    end;
    begin
        insert into storage.objects (bucket_id, name)
        values ('notestudy-documents', '00000000-0000-4000-8000-000000000002/10000000-0000-4000-8000-000000000001/test.pdf');
        raise exception 'Another account wrote a file to a foreign note';
    exception when insufficient_privilege then null;
    end;
end $$;

select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-000000000001', true);
-- Simulate successful Storage API deletion in this rollback-only test.
delete from storage.objects where bucket_id = 'notestudy-documents';
delete from public.ns_notes where id = '10000000-0000-4000-8000-000000000001';
delete from public.ns_mail_accounts where email = 'owner@example.invalid';
do $$
begin
    if exists (select 1 from public.ns_files) or exists (select 1 from public.ns_chunks)
       or exists (select 1 from public.ns_exchanges) or exists (select 1 from public.ns_study)
       or exists (select 1 from public.ns_mails) or exists (select 1 from public.ns_mail_drafts)
       or exists (select 1 from public.ns_mail_attachments) then
        raise exception 'Deleting the note or mail account did not cascade';
    end if;
end $$;
rollback;
