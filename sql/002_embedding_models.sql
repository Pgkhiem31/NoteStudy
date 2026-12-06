-- Separate embedding corpora while preserving existing uploads and vectors.
BEGIN;
SET LOCAL search_path = public, extensions;

ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS embedding_model TEXT;
CREATE INDEX IF NOT EXISTS idx_documents_embedding_model ON public.documents (embedding_model);

CREATE OR REPLACE FUNCTION public.upsert_document_with_chunks_model(
    p_embedding_model TEXT,
    p_doc_id TEXT,
    p_filename TEXT,
    p_title TEXT,
    p_tags TEXT[],
    p_page_count INTEGER,
    p_blank_pages INTEGER[],
    p_chunks JSONB
)
RETURNS TABLE (
    doc_id TEXT, filename TEXT, title TEXT, tags TEXT[], page_count INTEGER,
    chunk_count INTEGER, blank_pages INTEGER[], uploaded_at TIMESTAMPTZ, is_duplicate BOOLEAN
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
    saved RECORD;
BEGIN
    IF p_embedding_model IS NULL OR btrim(p_embedding_model) = '' THEN
        RAISE EXCEPTION 'Embedding model is required' USING ERRCODE = '22023';
    END IF;

    SELECT * INTO STRICT saved FROM public.upsert_document_with_chunks(
        p_doc_id, p_filename, p_title, p_tags, p_page_count, p_blank_pages, p_chunks
    );
    IF saved.is_duplicate THEN
        IF NOT EXISTS (
            SELECT 1 FROM public.documents d
            WHERE d.doc_id = p_doc_id AND d.embedding_model = p_embedding_model
        ) THEN
            RAISE EXCEPTION 'Document ID belongs to a different embedding corpus'
                USING ERRCODE = '22023';
        END IF;
    ELSE
        UPDATE public.documents d
        SET embedding_model = p_embedding_model
        WHERE d.doc_id = p_doc_id;
    END IF;

    RETURN QUERY SELECT
        saved.doc_id, saved.filename, saved.title, saved.tags, saved.page_count,
        saved.chunk_count, saved.blank_pages, saved.uploaded_at, saved.is_duplicate;
END;
$$;

CREATE OR REPLACE FUNCTION public.get_document_by_id_model(p_embedding_model TEXT, p_doc_id TEXT)
RETURNS TABLE (
    doc_id TEXT, filename TEXT, title TEXT, tags TEXT[], page_count INTEGER,
    chunk_count INTEGER, blank_pages INTEGER[], uploaded_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT d.doc_id, d.filename, d.title, d.tags, d.page_count, d.chunk_count, d.blank_pages, d.uploaded_at
    FROM public.documents d
    WHERE d.embedding_model = p_embedding_model AND d.doc_id = p_doc_id;
$$;

CREATE OR REPLACE FUNCTION public.list_documents_model(p_embedding_model TEXT)
RETURNS TABLE (
    doc_id TEXT, filename TEXT, title TEXT, tags TEXT[], page_count INTEGER,
    chunk_count INTEGER, blank_pages INTEGER[], uploaded_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT d.doc_id, d.filename, d.title, d.tags, d.page_count, d.chunk_count, d.blank_pages, d.uploaded_at
    FROM public.documents d
    WHERE d.embedding_model = p_embedding_model
    ORDER BY d.uploaded_at DESC, d.filename ASC;
$$;

CREATE OR REPLACE FUNCTION public.match_chunks_vector_model(
    p_embedding_model TEXT,
    query_embedding vector(1536),
    match_count INTEGER DEFAULT 20,
    filter_doc_id TEXT DEFAULT NULL,
    filter_filename TEXT DEFAULT NULL,
    filter_page_from INTEGER DEFAULT NULL,
    filter_page_to INTEGER DEFAULT NULL,
    filter_tags TEXT[] DEFAULT NULL
)
RETURNS TABLE (
    chunk_id TEXT,
    doc_id TEXT,
    filename TEXT,
    page_number INTEGER,
    chunk_index INTEGER,
    content TEXT,
    similarity DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
    SELECT
        dc.chunk_id,
        dc.doc_id,
        dc.filename,
        dc.page_number,
        dc.chunk_index,
        dc.content,
        1.0 - (dc.embedding <=> query_embedding) AS similarity
    FROM public.document_chunks dc
    INNER JOIN public.documents d ON d.doc_id = dc.doc_id
    WHERE d.embedding_model = p_embedding_model
      AND (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
      AND (filter_filename IS NULL OR dc.filename = filter_filename)
      AND (filter_page_from IS NULL OR dc.page_number >= filter_page_from)
      AND (filter_page_to IS NULL OR dc.page_number <= filter_page_to)
      AND (filter_tags IS NULL OR cardinality(filter_tags) = 0 OR d.tags && filter_tags)
    ORDER BY dc.embedding <=> query_embedding ASC
    LIMIT GREATEST(match_count, 1);
$$;

CREATE OR REPLACE FUNCTION public.match_chunks_bm25_model(
    p_embedding_model TEXT,
    query_tokens TEXT[],
    match_count INTEGER DEFAULT 20,
    filter_doc_id TEXT DEFAULT NULL,
    filter_filename TEXT DEFAULT NULL,
    filter_page_from INTEGER DEFAULT NULL,
    filter_page_to INTEGER DEFAULT NULL,
    filter_tags TEXT[] DEFAULT NULL,
    k1 DOUBLE PRECISION DEFAULT 1.5,
    b DOUBLE PRECISION DEFAULT 0.75
)
RETURNS TABLE (
    chunk_id TEXT,
    doc_id TEXT,
    filename TEXT,
    page_number INTEGER,
    chunk_index INTEGER,
    content TEXT,
    bm25_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    WITH filtered_corpus AS NOT MATERIALIZED (
        SELECT
            dc.chunk_id,
            dc.doc_id,
            dc.filename,
            dc.page_number,
            dc.chunk_index,
            dc.content,
            dc.tokens,
            dc.term_freqs,
            dc.doc_len
        FROM public.document_chunks dc
        INNER JOIN public.documents d ON d.doc_id = dc.doc_id
        WHERE d.embedding_model = p_embedding_model
          AND (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
          AND (filter_filename IS NULL OR dc.filename = filter_filename)
          AND (filter_page_from IS NULL OR dc.page_number >= filter_page_from)
          AND (filter_page_to IS NULL OR dc.page_number <= filter_page_to)
          AND (filter_tags IS NULL OR cardinality(filter_tags) = 0 OR d.tags && filter_tags)
    ),
    corpus_stats AS (
        SELECT
            COUNT(*)::DOUBLE PRECISION AS total_docs,
            GREATEST(COALESCE(AVG(fc.doc_len), 1.0), 1.0)::DOUBLE PRECISION AS avgdl
        FROM filtered_corpus fc
    ),
    unique_query_terms AS (
        SELECT DISTINCT qt.term
        FROM unnest(COALESCE(query_tokens, '{}'::TEXT[])) AS qt(term)
        WHERE qt.term <> ''
    ),
    candidate_docs AS (
        SELECT fc.*
        FROM filtered_corpus fc
        WHERE EXISTS (
            SELECT 1 FROM unique_query_terms uqt
        )
        AND fc.tokens && ARRAY(SELECT term FROM unique_query_terms)
    ),
    term_df AS (
        SELECT
            uqt.term,
            COUNT(fc.chunk_id)::DOUBLE PRECISION AS df
        FROM unique_query_terms uqt
        LEFT JOIN filtered_corpus fc
            ON fc.tokens @> ARRAY[uqt.term]
        GROUP BY uqt.term
    ),
    scored_docs AS (
        SELECT
            cd.chunk_id,
            cd.doc_id,
            cd.filename,
            cd.page_number,
            cd.chunk_index,
            cd.content,
            SUM(
                LN(((cs.total_docs - tdf.df + 0.5) / (tdf.df + 0.5)) + 1.0)
                * (
                    (COALESCE((cd.term_freqs ->> tdf.term)::DOUBLE PRECISION, 0.0) * (k1 + 1.0))
                    / NULLIF(
                        COALESCE((cd.term_freqs ->> tdf.term)::DOUBLE PRECISION, 0.0)
                        + k1 * (1.0 - b + b * (cd.doc_len::DOUBLE PRECISION / cs.avgdl)),
                        0.0
                    )
                )
            ) AS bm25_score
        FROM candidate_docs cd
        CROSS JOIN corpus_stats cs
        INNER JOIN term_df tdf
            ON cd.term_freqs ? tdf.term
        GROUP BY
            cd.chunk_id,
            cd.doc_id,
            cd.filename,
            cd.page_number,
            cd.chunk_index,
            cd.content
    )
    SELECT
        sd.chunk_id,
        sd.doc_id,
        sd.filename,
        sd.page_number,
        sd.chunk_index,
        sd.content,
        sd.bm25_score
    FROM scored_docs sd
    WHERE sd.bm25_score > 0.0
    ORDER BY sd.bm25_score DESC, sd.chunk_id ASC
    LIMIT GREATEST(match_count, 1);
$$;

CREATE OR REPLACE FUNCTION public.list_filtered_chunks_bm25_model(
    p_embedding_model TEXT,
    filter_doc_id TEXT DEFAULT NULL,
    filter_filename TEXT DEFAULT NULL,
    filter_page_from INTEGER DEFAULT NULL,
    filter_page_to INTEGER DEFAULT NULL,
    filter_tags TEXT[] DEFAULT NULL,
    page_limit INTEGER DEFAULT 500,
    page_offset INTEGER DEFAULT 0
)
RETURNS TABLE (
    chunk_id TEXT,
    doc_id TEXT,
    filename TEXT,
    page_number INTEGER,
    chunk_index INTEGER,
    content TEXT,
    term_freqs JSONB,
    doc_len INTEGER
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT
        dc.chunk_id,
        dc.doc_id,
        dc.filename,
        dc.page_number,
        dc.chunk_index,
        dc.content,
        dc.term_freqs,
        dc.doc_len
    FROM public.document_chunks dc
    INNER JOIN public.documents d ON d.doc_id = dc.doc_id
    WHERE d.embedding_model = p_embedding_model
      AND (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
      AND (filter_filename IS NULL OR dc.filename = filter_filename)
      AND (filter_page_from IS NULL OR dc.page_number >= filter_page_from)
      AND (filter_page_to IS NULL OR dc.page_number <= filter_page_to)
      AND (filter_tags IS NULL OR cardinality(filter_tags) = 0 OR d.tags && filter_tags)
    ORDER BY dc.chunk_id ASC
    LIMIT GREATEST(page_limit, 1)
    OFFSET GREATEST(page_offset, 0);
$$;

REVOKE ALL ON FUNCTION public.upsert_document_with_chunks_model(TEXT, TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.upsert_document_with_chunks_model(TEXT, TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB) TO service_role;
REVOKE ALL ON FUNCTION public.get_document_by_id_model(TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_document_by_id_model(TEXT, TEXT) TO service_role;
REVOKE ALL ON FUNCTION public.list_documents_model(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.list_documents_model(TEXT) TO service_role;
REVOKE ALL ON FUNCTION public.match_chunks_vector_model(TEXT, vector, INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.match_chunks_vector_model(TEXT, vector, INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[]) TO service_role;
REVOKE ALL ON FUNCTION public.match_chunks_bm25_model(TEXT, TEXT[], INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[], DOUBLE PRECISION, DOUBLE PRECISION) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.match_chunks_bm25_model(TEXT, TEXT[], INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[], DOUBLE PRECISION, DOUBLE PRECISION) TO service_role;
REVOKE ALL ON FUNCTION public.list_filtered_chunks_bm25_model(TEXT, TEXT, TEXT, INTEGER, INTEGER, TEXT[], INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.list_filtered_chunks_bm25_model(TEXT, TEXT, TEXT, INTEGER, INTEGER, TEXT[], INTEGER, INTEGER) TO service_role;

NOTIFY pgrst, 'reload schema';
COMMIT;
