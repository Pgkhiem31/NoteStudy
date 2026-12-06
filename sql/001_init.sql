-- NoteStudy PostgreSQL / Supabase Migration
-- Safe single-user localhost backend pattern:
--   * RLS enabled on all tables with zero anon/authenticated policies (default deny).
--   * All table & RPC privileges revoked from PUBLIC, anon, and authenticated.
--   * Privileges granted exclusively to backend service_role.

BEGIN;
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
SET LOCAL search_path = public, extensions;
GRANT USAGE ON SCHEMA extensions TO service_role;

CREATE TABLE IF NOT EXISTS public.documents (
    doc_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    title TEXT,
    tags TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    page_count INTEGER NOT NULL CHECK (page_count >= 1),
    chunk_count INTEGER NOT NULL CHECK (chunk_count >= 0),
    blank_pages INTEGER[] NOT NULL DEFAULT '{}'::INTEGER[],
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.document_chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES public.documents (doc_id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL,
    embedding vector(1536) NOT NULL,
    tokens TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    term_freqs JSONB NOT NULL DEFAULT '{}'::JSONB,
    doc_len INTEGER NOT NULL CHECK (doc_len >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (doc_id, page_number, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_documents_filename
    ON public.documents (filename);

CREATE INDEX IF NOT EXISTS idx_documents_tags_gin
    ON public.documents USING gin (tags);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_page
    ON public.document_chunks (doc_id, page_number, chunk_index);

CREATE INDEX IF NOT EXISTS idx_chunks_tokens_gin
    ON public.document_chunks USING gin (tokens);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON public.document_chunks USING hnsw (embedding vector_cosine_ops);

-- Enable Row Level Security with no public/anon/authenticated policies.
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.documents FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.document_chunks FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.documents TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.document_chunks TO service_role;

-- Atomic transactional ingest RPC: inserts document + vectors + persisted BM25 term data
-- in one transaction. Duplicate SHA-256 uploads preserve the original document and filename.
CREATE OR REPLACE FUNCTION public.upsert_document_with_chunks(
    p_doc_id TEXT,
    p_filename TEXT,
    p_title TEXT,
    p_tags TEXT[],
    p_page_count INTEGER,
    p_blank_pages INTEGER[],
    p_chunks JSONB
)
RETURNS TABLE (
    doc_id TEXT,
    filename TEXT,
    title TEXT,
    tags TEXT[],
    page_count INTEGER,
    chunk_count INTEGER,
    blank_pages INTEGER[],
    uploaded_at TIMESTAMPTZ,
    is_duplicate BOOLEAN
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
    v_existing public.documents%ROWTYPE;
    v_chunk_count INTEGER;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(p_doc_id));

    SELECT * INTO v_existing
    FROM public.documents d
    WHERE d.doc_id = p_doc_id;

    IF FOUND THEN
        RETURN QUERY
        SELECT
            v_existing.doc_id,
            v_existing.filename,
            v_existing.title,
            v_existing.tags,
            v_existing.page_count,
            v_existing.chunk_count,
            v_existing.blank_pages,
            v_existing.uploaded_at,
            TRUE;
        RETURN;
    END IF;

    v_chunk_count := COALESCE(jsonb_array_length(p_chunks), 0);

    INSERT INTO public.documents (
        doc_id,
        filename,
        title,
        tags,
        page_count,
        chunk_count,
        blank_pages
    )
    VALUES (
        p_doc_id,
        p_filename,
        p_title,
        COALESCE(p_tags, '{}'::TEXT[]),
        p_page_count,
        v_chunk_count,
        COALESCE(p_blank_pages, '{}'::INTEGER[])
    )
    RETURNING * INTO v_existing;

    IF v_chunk_count > 0 THEN
        INSERT INTO public.document_chunks (
            chunk_id,
            doc_id,
            filename,
            page_number,
            chunk_index,
            content,
            embedding,
            tokens,
            term_freqs,
            doc_len
        )
        SELECT
            c.chunk_id,
            p_doc_id,
            p_filename,
            c.page_number,
            c.chunk_index,
            c.content,
            c.embedding::vector(1536),
            c.tokens,
            c.term_freqs,
            c.doc_len
        FROM jsonb_to_recordset(p_chunks) AS c(
            chunk_id TEXT,
            page_number INTEGER,
            chunk_index INTEGER,
            content TEXT,
            embedding TEXT,
            tokens TEXT[],
            term_freqs JSONB,
            doc_len INTEGER
        );
    END IF;

    RETURN QUERY
    SELECT
        v_existing.doc_id,
        v_existing.filename,
        v_existing.title,
        v_existing.tags,
        v_existing.page_count,
        v_existing.chunk_count,
        v_existing.blank_pages,
        v_existing.uploaded_at,
        FALSE;
END;
$$;

-- Parameterized pgvector HNSW cosine search RPC with shared metadata filters.
CREATE OR REPLACE FUNCTION public.match_chunks_vector(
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
SET hnsw.iterative_scan = strict_order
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
    WHERE (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
      AND (filter_filename IS NULL OR dc.filename = filter_filename)
      AND (filter_page_from IS NULL OR dc.page_number >= filter_page_from)
      AND (filter_page_to IS NULL OR dc.page_number <= filter_page_to)
      AND (filter_tags IS NULL OR cardinality(filter_tags) = 0 OR d.tags && filter_tags)
    ORDER BY dc.embedding <=> query_embedding ASC
    LIMIT GREATEST(match_count, 1);
$$;

-- Parameterized exact BM25 scoring over the filtered persisted corpus (no ts_rank).
CREATE OR REPLACE FUNCTION public.match_chunks_bm25(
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
        WHERE (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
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

-- Paginated persisted term-data reader for optional Python-side exact BM25 scoring.
CREATE OR REPLACE FUNCTION public.list_filtered_chunks_bm25(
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
    WHERE (filter_doc_id IS NULL OR dc.doc_id = filter_doc_id)
      AND (filter_filename IS NULL OR dc.filename = filter_filename)
      AND (filter_page_from IS NULL OR dc.page_number >= filter_page_from)
      AND (filter_page_to IS NULL OR dc.page_number <= filter_page_to)
      AND (filter_tags IS NULL OR cardinality(filter_tags) = 0 OR d.tags && filter_tags)
    ORDER BY dc.chunk_id ASC
    LIMIT GREATEST(page_limit, 1)
    OFFSET GREATEST(page_offset, 0);
$$;

CREATE OR REPLACE FUNCTION public.get_document_by_id(p_doc_id TEXT)
RETURNS TABLE (
    doc_id TEXT,
    filename TEXT,
    title TEXT,
    tags TEXT[],
    page_count INTEGER,
    chunk_count INTEGER,
    blank_pages INTEGER[],
    uploaded_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT
        d.doc_id,
        d.filename,
        d.title,
        d.tags,
        d.page_count,
        d.chunk_count,
        d.blank_pages,
        d.uploaded_at
    FROM public.documents d
    WHERE d.doc_id = p_doc_id;
$$;

CREATE OR REPLACE FUNCTION public.list_documents()
RETURNS TABLE (
    doc_id TEXT,
    filename TEXT,
    title TEXT,
    tags TEXT[],
    page_count INTEGER,
    chunk_count INTEGER,
    blank_pages INTEGER[],
    uploaded_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT
        d.doc_id,
        d.filename,
        d.title,
        d.tags,
        d.page_count,
        d.chunk_count,
        d.blank_pages,
        d.uploaded_at
    FROM public.documents d
    ORDER BY d.uploaded_at DESC, d.filename ASC;
$$;

-- Lock down all RPC functions exclusively to service_role.
REVOKE ALL ON FUNCTION public.upsert_document_with_chunks(TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.match_chunks_vector(vector(1536), INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[]) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.match_chunks_bm25(TEXT[], INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[], DOUBLE PRECISION, DOUBLE PRECISION) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.list_filtered_chunks_bm25(TEXT, TEXT, INTEGER, INTEGER, TEXT[], INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.get_document_by_id(TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.list_documents() FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.upsert_document_with_chunks(TEXT, TEXT, TEXT, TEXT[], INTEGER, INTEGER[], JSONB) TO service_role;
GRANT EXECUTE ON FUNCTION public.match_chunks_vector(vector(1536), INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[]) TO service_role;
GRANT EXECUTE ON FUNCTION public.match_chunks_bm25(TEXT[], INTEGER, TEXT, TEXT, INTEGER, INTEGER, TEXT[], DOUBLE PRECISION, DOUBLE PRECISION) TO service_role;
GRANT EXECUTE ON FUNCTION public.list_filtered_chunks_bm25(TEXT, TEXT, INTEGER, INTEGER, TEXT[], INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.get_document_by_id(TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.list_documents() TO service_role;
COMMIT;
