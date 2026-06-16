-- =============================================================================
-- SCG Procurement AI — Phase 4.1: pgvector Schema for Hybrid SKU Matching
-- =============================================================================
-- Run this in the Supabase SQL Editor (or any PostgreSQL 14+ with pgvector).
-- Idempotent: safe to re-run (uses IF NOT EXISTS / CREATE OR REPLACE).
--
-- Tables created:
--   sku_master          — SKU reference catalogue (name_th, name_en, category, ...)
--   sku_embedding_log   — audit trail of embedding generations
--
-- Extensions required:
--   vector  (pgvector)   — cosine/L2 vector similarity
--   pg_trgm              — trigram fuzzy matching for SKU codes / names
--
-- Indexes:
--   HNSW on embedding    — fast ANN vector search (cosine distance)
--   GIN trigram on names — fuzzy ILIKE / similarity() matching
--   B-tree on sku_code   — exact SKU lookup
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Extensions
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector
CREATE EXTENSION IF NOT EXISTS pg_trgm;      -- trigram fuzzy text matching
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";  -- uuid generation

-- ---------------------------------------------------------------------------
-- 2. SKU Master Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sku_master (
    -- Primary key
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),

    -- Identity
    sku_code        VARCHAR(32)  NOT NULL UNIQUE,
    barcode         VARCHAR(32),

    -- Multilingual names
    name_th         TEXT         NOT NULL,
    name_en         TEXT         NOT NULL,
    search_text     TEXT         NOT NULL,   -- pre-computed: name_th + name_en + category + spec

    -- Classification
    category        VARCHAR(64)  NOT NULL,
    subcategory     VARCHAR(64),
    brand           VARCHAR(64),

    -- Commercial
    unit            VARCHAR(32)  NOT NULL,   -- Thai unit (ชิ้น, กล่อง, เมตร, ...)
    unit_price      NUMERIC(12,2) NOT NULL CHECK (unit_price > 0),
    spec            TEXT,                    -- free-text specification

    -- Embedding (384-dim = MiniLM compatible; adjust vector() size if using OpenAI)
    embedding       vector(384),

    -- Lifecycle
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,

    -- Timestamps
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),

    -- Constraint: search_text must be non-empty
    CONSTRAINT sku_search_text_chk CHECK (length(search_text) > 0)
);

-- ---------------------------------------------------------------------------
-- 3. Indexes
-- ---------------------------------------------------------------------------

-- 3a. B-tree for exact SKU code lookups (O(1) equality)
CREATE INDEX IF NOT EXISTS idx_sku_master_sku_code
    ON sku_master (sku_code);

-- 3b. B-tree for category filtering (pre-filter before vector search)
CREATE INDEX IF NOT EXISTS idx_sku_master_category
    ON sku_master (category)
    WHERE is_active = TRUE;

-- 3c. HNSW index for fast approximate nearest-neighbour cosine search
--     m=16, ef_construction=64 — good recall/perf balance for ≤100k rows
--     Uses vector_cosine_ops for cosine distance (1 - cosine_similarity)
CREATE INDEX IF NOT EXISTS idx_sku_master_embedding_hnsw
    ON sku_master
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 3d. GIN trigram indexes for fuzzy text matching (similarity(), ILIKE)
--     Covers both Thai and English names for pg_trgm operations
CREATE INDEX IF NOT EXISTS idx_sku_master_name_th_trgm
    ON sku_master
    USING gin (name_th gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_sku_master_name_en_trgm
    ON sku_master
    USING gin (name_en gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_sku_master_search_text_trgm
    ON sku_master
    USING gin (search_text gin_trgm_ops);

-- ---------------------------------------------------------------------------
-- 4. Updated_at trigger
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS sku_master_updated_at ON sku_master;
CREATE TRIGGER sku_master_updated_at
    BEFORE UPDATE ON sku_master
    FOR EACH ROW
    EXECUTE FUNCTION trg_set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. Embedding audit log
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sku_embedding_log (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    sku_id          UUID NOT NULL REFERENCES sku_master(id) ON DELETE CASCADE,
    backend         VARCHAR(32)  NOT NULL,   -- tfidf, sentence_transformers, openai, gemini
    model_name      VARCHAR(128),
    dimensions      INTEGER      NOT NULL,
    generated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_embedding_log_sku
    ON sku_embedding_log (sku_id);

CREATE INDEX IF NOT EXISTS idx_embedding_log_backend
    ON sku_embedding_log (backend, generated_at DESC);

-- ---------------------------------------------------------------------------
-- 6. Hybrid search function — combines pgvector cosine + pg_trgm similarity
-- ---------------------------------------------------------------------------
-- Usage:
--   SELECT * FROM hybrid_sku_search(
--       query_embedding := '[0.1, 0.2, ...]'::vector,
--       query_text      := 'ปูนซีเมนต์',
--       match_count     := 10,
--       weight_semantic := 0.7,
--       weight_fuzzy    := 0.3
--   );
--
-- Returns: sku_code, name_th, name_en, category, unit_price,
--          semantic_score, fuzzy_score, combined_score
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION hybrid_sku_search(
    query_embedding  vector DEFAULT NULL,
    query_text       TEXT   DEFAULT NULL,
    match_count      INTEGER DEFAULT 10,
    weight_semantic  NUMERIC DEFAULT 0.7,
    weight_fuzzy     NUMERIC DEFAULT 0.3,
    category_filter  TEXT   DEFAULT NULL
)
RETURNS TABLE (
    sku_code        VARCHAR,
    name_th         TEXT,
    name_en         TEXT,
    category        VARCHAR,
    unit            VARCHAR,
    unit_price      NUMERIC,
    semantic_score  FLOAT,
    fuzzy_score     FLOAT,
    combined_score  FLOAT
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    WITH semantic AS (
        SELECT
            s.sku_code,
            s.name_th,
            s.name_en,
            s.category,
            s.unit,
            s.unit_price,
            -- cosine distance → similarity [0, 1]
            (1.0 - (s.embedding <=> query_embedding))::FLOAT AS semantic_score,
            0.0::FLOAT AS fuzzy_score
        FROM sku_master s
        WHERE s.is_active = TRUE
          AND s.embedding IS NOT NULL
          AND (category_filter IS NULL OR s.category = category_filter)
        ORDER BY s.embedding <=> query_embedding
        LIMIT match_count * 3   -- over-fetch for re-ranking
    ),
    fuzzy AS (
        SELECT
            s.sku_code,
            s.name_th,
            s.name_en,
            s.category,
            s.unit,
            s.unit_price,
            0.0::FLOAT AS semantic_score,
            similarity(s.search_text, query_text)::FLOAT AS fuzzy_score
        FROM sku_master s
        WHERE s.is_active = TRUE
          AND (category_filter IS NULL OR s.category = category_filter)
          AND s.search_text % query_text          -- trigram similarity threshold
        ORDER BY fuzzy_score DESC
        LIMIT match_count * 3
    ),
    combined AS (
        -- Merge semantic + fuzzy results, taking max score per SKU
        SELECT
            COALESCE(sem.sku_code, fuz.sku_code) AS sku_code,
            COALESCE(sem.name_th, fuz.name_th)   AS name_th,
            COALESCE(sem.name_en, fuz.name_en)   AS name_en,
            COALESCE(sem.category, fuz.category)  AS category,
            COALESCE(sem.unit, fuz.unit)           AS unit,
            COALESCE(sem.unit_price, fuz.unit_price) AS unit_price,
            COALESCE(sem.semantic_score, 0.0)  AS semantic_score,
            COALESCE(fuz.fuzzy_score, 0.0)     AS fuzzy_score
        FROM semantic sem
        FULL OUTER JOIN fuzzy fuz USING (sku_code, name_th, name_en, category, unit, unit_price)
    )
    SELECT
        c.sku_code,
        c.name_th,
        c.name_en,
        c.category,
        c.unit,
        c.unit_price,
        c.semantic_score,
        c.fuzzy_score,
        -- Weighted combination
        (weight_semantic * c.semantic_score + weight_fuzzy * c.fuzzy_score)::FLOAT AS combined_score
    FROM combined c
    ORDER BY combined_score DESC
    LIMIT match_count;
END;
$$;

-- ---------------------------------------------------------------------------
-- 7. RLS (Row Level Security) — Supabase best practice
-- ---------------------------------------------------------------------------
ALTER TABLE sku_master ENABLE ROW LEVEL SECURITY;
ALTER TABLE sku_embedding_log ENABLE ROW LEVEL SECURITY;

-- Read access: anon + authenticated can read active SKUs (reference data)
CREATE POLICY "sku_master_read_active"
    ON sku_master FOR SELECT
    TO anon, authenticated
    USING (is_active = TRUE);

-- Write access: service_role only (seeding via backend)
-- (service_role bypasses RLS automatically — no policy needed)

-- Embedding log: service_role only (audit trail)
CREATE POLICY "embedding_log_service_only"
    ON sku_embedding_log FOR ALL
    TO authenticated
    USING (false) WITH CHECK (false);

-- ---------------------------------------------------------------------------
-- 8. Helpful comments
-- ---------------------------------------------------------------------------
COMMENT ON TABLE sku_master IS 'SKU reference catalogue for procurement hybrid matching (Phase 4)';
COMMENT ON COLUMN sku_master.embedding IS '384-dim L2-normalized embedding for cosine similarity search';
COMMENT ON COLUMN sku_master.search_text IS 'Pre-computed concatenation of name_th + name_en + category + spec for trigram matching';
COMMENT ON FUNCTION hybrid_sku_search IS 'Hybrid search combining pgvector cosine similarity and pg_trgm fuzzy matching';
