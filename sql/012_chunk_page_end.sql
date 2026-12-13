-- Return the full page range for each retrieved chunk. Run after 011.
begin;
set local search_path = public, extensions;

drop function public.ns_search_vector(uuid, text, vector, integer, text, text, text[]);
drop function public.ns_list_chunks(uuid, text, text, text, text[], integer, integer);

create function public.ns_search_vector(
    p_note_id uuid, p_embedding_model text, query_embedding vector(1536), match_count integer,
    filter_doc_id text, filter_filename text, filter_tags text[]
) returns table (chunk_id text, doc_id text, filename text, page_number integer, page_end integer,
                 chunk_index integer, content text, similarity double precision)
language sql stable security invoker set search_path = pg_catalog, public, extensions as $$
    select c.chunk_id, f.doc_id, f.filename, c.page_number, coalesce(c.page_end, c.page_number),
           c.chunk_index, c.content,
           1 - (c.embedding <=> query_embedding)
    from public.ns_chunks c join public.ns_files f
      on (f.user_id, f.note_id, f.id) = (c.user_id, c.note_id, c.file_id)
    where c.user_id = (select auth.uid()) and c.note_id = p_note_id
      and f.embedding_model = p_embedding_model and f.status = 'ready'
      and (filter_doc_id is null or f.doc_id = filter_doc_id)
      and (filter_filename is null or f.filename = filter_filename)
      and (filter_tags is null or f.document->'tags' @> to_jsonb(filter_tags))
    order by c.embedding <=> query_embedding, c.chunk_id
    limit greatest(0, least(match_count, 100));
$$;

create function public.ns_list_chunks(
    p_note_id uuid, p_embedding_model text, filter_doc_id text, filter_filename text,
    filter_tags text[], page_limit integer, page_offset integer
) returns table (chunk_id text, doc_id text, filename text, page_number integer, page_end integer,
                 chunk_index integer, content text, term_freqs jsonb, doc_len integer)
language sql stable security invoker set search_path = '' as $$
    select c.chunk_id, f.doc_id, f.filename, c.page_number, coalesce(c.page_end, c.page_number),
           c.chunk_index, c.content, c.term_freqs, c.doc_len
    from public.ns_chunks c join public.ns_files f
      on (f.user_id, f.note_id, f.id) = (c.user_id, c.note_id, c.file_id)
    where c.user_id = (select auth.uid()) and c.note_id = p_note_id
      and f.embedding_model = p_embedding_model and f.status = 'ready'
      and (filter_doc_id is null or f.doc_id = filter_doc_id)
      and (filter_filename is null or f.filename = filter_filename)
      and (filter_tags is null or f.document->'tags' @> to_jsonb(filter_tags))
    order by f.filename, f.doc_id, c.page_number, c.chunk_index, c.chunk_id
    limit greatest(0, least(page_limit, 2000)) offset greatest(0, page_offset);
$$;

revoke all on function public.ns_search_vector(uuid, text, vector, integer, text, text, text[]) from public, anon;
revoke all on function public.ns_list_chunks(uuid, text, text, text, text[], integer, integer) from public, anon;
grant execute on function public.ns_search_vector(uuid, text, vector, integer, text, text, text[]) to authenticated;
grant execute on function public.ns_list_chunks(uuid, text, text, text, text[], integer, integer) to authenticated;
commit;
