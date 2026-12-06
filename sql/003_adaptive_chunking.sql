-- Track the chunking configuration and replace a document's index atomically on re-upload.
BEGIN;
SET LOCAL search_path = public, extensions;

ALTER TABLE public.documents
    ADD COLUMN IF NOT EXISTS chunking_version TEXT;

ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS page_end INTEGER CHECK (page_end >= page_number),
    ADD COLUMN IF NOT EXISTS section_title TEXT,
    ADD COLUMN IF NOT EXISTS chunk_strategy TEXT NOT NULL DEFAULT 'fixed'
        CHECK (chunk_strategy IN ('fixed', 'recursive', 'structural', 'semantic'));

CREATE OR REPLACE FUNCTION public.get_document_index_model(p_embedding_model TEXT, p_doc_id TEXT)
RETURNS TABLE (
    doc_id TEXT, filename TEXT, title TEXT, tags TEXT[], page_count INTEGER,
    chunk_count INTEGER, blank_pages INTEGER[], uploaded_at TIMESTAMPTZ, chunking_version TEXT
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT d.doc_id, d.filename, d.title, d.tags, d.page_count, d.chunk_count,
           d.blank_pages, d.uploaded_at, d.chunking_version
    FROM public.documents d
    WHERE d.embedding_model = p_embedding_model AND d.doc_id = p_doc_id;
$$;

CREATE OR REPLACE FUNCTION public.upsert_document_adaptive_model(
    p_embedding_model TEXT,
    p_doc_id TEXT,
    p_filename TEXT,
    p_title TEXT,
    p_tags TEXT[],
    p_page_count INTEGER,
    p_blank_pages INTEGER[],
    p_chunks JSONB,
    p_chunking_version TEXT
)
RETURNS TABLE (
    doc_id TEXT, filename TEXT, title TEXT, tags TEXT[], page_count INTEGER,
    chunk_count INTEGER, blank_pages INTEGER[], uploaded_at TIMESTAMPTZ,
    chunking_version TEXT, is_duplicate BOOLEAN
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
    saved public.documents%ROWTYPE;
    duplicate BOOLEAN := FALSE;
    total_chunks INTEGER := COALESCE(jsonb_array_length(p_chunks), 0);
BEGIN
    IF NULLIF(btrim(p_embedding_model), '') IS NULL
       OR NULLIF(btrim(p_chunking_version), '') IS NULL
       OR total_chunks < 1 THEN
        RAISE EXCEPTION 'Embedding model, chunking version and at least one chunk are required'
            USING ERRCODE = '22023';
    END IF;

    -- Use the same transaction-scoped lock as the original ingestion RPC.
    PERFORM pg_advisory_xact_lock(hashtext(p_doc_id));

    SELECT * INTO saved FROM public.documents d WHERE d.doc_id = p_doc_id FOR UPDATE;
    IF FOUND THEN
        IF saved.embedding_model IS DISTINCT FROM p_embedding_model THEN
            RAISE EXCEPTION 'Document ID belongs to a different embedding corpus'
                USING ERRCODE = '22023';
        END IF;
        duplicate := saved.chunking_version IS NOT DISTINCT FROM p_chunking_version;
        IF NOT duplicate THEN
            DELETE FROM public.document_chunks dc WHERE dc.doc_id = p_doc_id;
            UPDATE public.documents d
            SET page_count = p_page_count,
                chunk_count = total_chunks,
                blank_pages = COALESCE(p_blank_pages, '{}'::INTEGER[]),
                chunking_version = p_chunking_version
            WHERE d.doc_id = p_doc_id
            RETURNING * INTO saved;
        END IF;
    ELSE
        INSERT INTO public.documents (
            doc_id, filename, title, tags, page_count, chunk_count, blank_pages,
            embedding_model, chunking_version
        )
        VALUES (
            p_doc_id, p_filename, p_title, COALESCE(p_tags, '{}'::TEXT[]),
            p_page_count, total_chunks, COALESCE(p_blank_pages, '{}'::INTEGER[]),
            p_embedding_model, p_chunking_version
        )
        RETURNING * INTO saved;
    END IF;

    IF NOT duplicate THEN
        INSERT INTO public.document_chunks (
            chunk_id, doc_id, filename, page_number, page_end, chunk_index, content,
            embedding, tokens, term_freqs, doc_len, section_title, chunk_strategy
        )
        SELECT c.chunk_id, p_doc_id, saved.filename, c.page_number,
               COALESCE(c.page_end, c.page_number), c.chunk_index, c.content,
               c.embedding::vector(1536), c.tokens, c.term_freqs, c.doc_len,
               c.section_title, c.chunk_strategy
        FROM jsonb_to_recordset(p_chunks) AS c(
            chunk_id TEXT, page_number INTEGER, page_end INTEGER, chunk_index INTEGER,
            content TEXT, embedding TEXT, tokens TEXT[], term_freqs JSONB,
            doc_len INTEGER, section_title TEXT, chunk_strategy TEXT
        );
    END IF;

    RETURN QUERY SELECT saved.doc_id, saved.filename, saved.title, saved.tags, saved.page_count,
                  saved.chunk_count, saved.blank_pages, saved.uploaded_at, saved.chunking_version, duplicate;
END;
$$;

REVOKE ALL ON FUNCTION public.get_document_index_model(TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_document_index_model(TEXT, TEXT) TO service_role;
REVOKE ALL ON FUNCTION public.upsert_document_adaptive_model(TEXT, TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.upsert_document_adaptive_model(TEXT, TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB, TEXT) TO service_role;

NOTIFY pgrst, 'reload schema';
COMMIT;
