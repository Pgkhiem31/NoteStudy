-- Index a file in batches, so one request stays small and fast whatever the file length. Run after 004; safe to run again.
-- Run this BEFORE starting the backend that sends batches: it replaces ns_commit_index.
begin;
set local search_path = public, extensions;

-- Adds one batch of chunks to a file that is being indexed. The first batch drops the chunks of an earlier try.
-- Chunks stay invisible to search until ns_finish_index marks the file ready. Sending a batch again is harmless.
create or replace function public.ns_stage_chunks(
    p_note_id uuid, p_attempt uuid, p_doc_id text, p_embedding_model text, p_chunks jsonb, p_first boolean
) returns integer
language plpgsql security invoker set search_path = pg_catalog, public, extensions as $$
declare selected public.ns_files; added integer;
begin
    perform 1 from public.ns_notes
    where id = p_note_id and user_id = (select auth.uid()) and not deleting for update;
    if not found then raise exception 'ns_stage_chunks: note not found'; end if;
    select f.* into selected from public.ns_files f
    where f.note_id = p_note_id and f.user_id = (select auth.uid()) and f.doc_id = p_doc_id
      and f.embedding_model = p_embedding_model and f.status = 'indexing' and f.attempt = p_attempt for update;
    if not found then raise exception 'ns_stage_chunks: file is not being indexed by this attempt'; end if;

    if p_first then
        delete from public.ns_chunks c
        where c.user_id = selected.user_id and c.note_id = p_note_id and c.file_id = selected.id;
    end if;
    insert into public.ns_chunks (
        user_id, note_id, file_id, chunk_id, page_number, chunk_index, page_end, section_title,
        chunk_strategy, content, embedding, tokens, term_freqs, doc_len
    )
    select selected.user_id, p_note_id, selected.id, c.chunk_id, c.page_number, c.chunk_index,
           c.page_end, c.section_title, c.chunk_strategy, c.content, c.embedding::vector(1536),
           coalesce(c.tokens, '{}'), c.term_freqs, c.doc_len
    from jsonb_to_recordset(p_chunks) as c(
        chunk_id text, page_number integer, chunk_index integer, page_end integer, section_title text,
        chunk_strategy text, content text, embedding text, tokens text[], term_freqs jsonb, doc_len integer
    )
    on conflict (user_id, note_id, file_id, chunk_id) do nothing;
    get diagnostics added = row_count;
    return added;
end $$;

-- Marks the file ready once all its batches are in, with the chunk count taken from what was stored.
create or replace function public.ns_finish_index(
    p_note_id uuid, p_attempt uuid, p_doc_id text, p_filename text, p_title text, p_tags text[],
    p_page_count integer, p_blank_pages integer[], p_chunking_version text, p_embedding_model text
) returns table (
    doc_id text, filename text, title text, tags text[], page_count integer, blank_pages integer[],
    chunk_count integer, chunking_version text, uploaded_at timestamptz, is_duplicate boolean
)
language plpgsql security invoker set search_path = pg_catalog, public, extensions as $$
declare selected public.ns_files; metadata jsonb; stored integer;
begin
    perform 1 from public.ns_notes
    where id = p_note_id and user_id = (select auth.uid()) and not deleting for update;
    if not found then return; end if;
    select f.* into selected from public.ns_files f
    where f.note_id = p_note_id and f.user_id = (select auth.uid()) and f.doc_id = p_doc_id
      and f.embedding_model = p_embedding_model and f.status = 'indexing' and f.attempt = p_attempt for update;
    if not found then return; end if;

    select count(*) into stored from public.ns_chunks c
    where c.user_id = selected.user_id and c.note_id = p_note_id and c.file_id = selected.id;
    metadata := jsonb_build_object(
        'doc_id', p_doc_id, 'filename', p_filename, 'title', p_title, 'tags', p_tags,
        'page_count', p_page_count, 'blank_pages', p_blank_pages, 'chunk_count', stored,
        'chunking_version', p_chunking_version, 'uploaded_at', selected.created_at
    );
    update public.ns_files set document = metadata, status = 'ready', error = null, attempt = null
    where id = selected.id and user_id = selected.user_id;
    update public.ns_notes set updated_at = now() where id = p_note_id and user_id = selected.user_id;
    return query select p_doc_id, p_filename, p_title, p_tags, p_page_count, p_blank_pages,
                        stored, p_chunking_version, selected.created_at, false;
end $$;

revoke all on function public.ns_stage_chunks(uuid, uuid, text, text, jsonb, boolean) from public, anon;
revoke all on function public.ns_finish_index(uuid, uuid, text, text, text, text[], integer, integer[], text, text) from public, anon;
grant execute on function public.ns_stage_chunks(uuid, uuid, text, text, jsonb, boolean) to authenticated;
grant execute on function public.ns_finish_index(uuid, uuid, text, text, text, text[], integer, integer[], text, text) to authenticated;

-- The single-request version no longer has a caller.
drop function if exists public.ns_commit_index(uuid, uuid, text, text, text, text[], integer, integer[], jsonb, text, text);
commit;
