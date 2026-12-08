-- Run in a disposable Supabase database after sql/004_account_notestudy.sql.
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
do $$
begin
    if exists (select 1 from public.ns_notes where id = '10000000-0000-4000-8000-000000000001')
       or exists (select 1 from public.ns_files) or exists (select 1 from public.ns_chunks)
       or exists (select 1 from public.ns_exchanges)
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
do $$
begin
    if exists (select 1 from public.ns_files) or exists (select 1 from public.ns_chunks)
       or exists (select 1 from public.ns_exchanges) then
        raise exception 'Deleting the note did not cascade';
    end if;
end $$;
rollback;
