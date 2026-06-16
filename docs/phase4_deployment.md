# Phase 4: Hybrid SKU Search Pipeline — Deployment Guide

## Overview

This pipeline implements hybrid search for SKU matching using:
- **pgvector** (HNSW index) for semantic vector similarity
- **pg_trgm** (GIN index) for fuzzy text matching
- **TF-IDF/SVD** embeddings (384-dim, L2-normalized) as the default backend

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Search Request                     │
│         (text query: Thai/English SKU name)          │
└──────────────┬──────────────────┬────────────────────┘
               │                  │
    ┌──────────▼────────┐  ┌─────▼──────────┐
    │  Embedding Service │  │  Fuzzy Matcher │
    │  (TF-IDF → 384-dim)│  │  (pg_trgm GIN) │
    └──────────┬────────┘  └─────┬──────────┘
               │                  │
    ┌──────────▼────────┐  ┌─────▼──────────┐
    │  pgvector HNSW    │  │  trigram search │
    │  cosine distance  │  │  similarity()   │
    └──────────┬────────┘  └─────┬──────────┘
               │                  │
    ┌──────────▼──────────────────▼────────────────────┐
    │          hybrid_sku_search() SQL function        │
    │   score = 0.7 × semantic + 0.3 × fuzzy           │
    └──────────────────────┬───────────────────────────┘
                           │
    ┌──────────────────────▼───────────────────────────┐
    │              SearchResult + MatchResult          │
    │    confidence tiers: auto (>0.75) / fuzzy /      │
    │    manual (<0.45)                                 │
    └──────────────────────────────────────────────────┘
```

## Files Created

| File | Purpose |
|------|---------|
| `ml_tools/matching/__init__.py` | Package init, exports public API |
| `ml_tools/matching/models.py` | Pydantic models: SKU, SearchResult, MatchResult, EmbeddingConfig |
| `ml_tools/matching/schema.sql` | PostgreSQL DDL: extensions, table, indexes, search function |
| `ml_tools/matching/sku_repository.py` | OOP repository: CRUD + vector search + fuzzy match + hybrid |
| `ml_tools/matching/embedding_service.py` | Pluggable embeddings: TF-IDF/SVD, sentence-transformers, OpenAI |
| `scripts/seed_sku_database.py` | Generate 1,200 synthetic SKUs across 8 categories |
| `scripts/create_embeddings.py` | Generate and store 384-dim TF-IDF embeddings |
| `scripts/deploy_to_supabase.py` | Deploy schema + data + embeddings to PostgreSQL/Supabase |

## Data Artifacts (generated)

| File | Size | Description |
|------|------|-------------|
| `data/sku_master/sku_master_1200_seed42.json` | 656 KB | 1,200 validated SKUs |
| `data/sku_master/embeddings_tfidf_1200.json` | 10.0 MB | 1,200 × 384-dim vectors |
| `data/sku_master/tfidf_model.pkl` | 15 MB | Fitted TF-IDF/SVD model |

## Local Testing Results (all passed)

1. **Pydantic validation**: 1,200 SKUs validated across 8 categories
2. **Embedding quality**: 384-dim, L2-normalized, zero NaN/Inf
3. **Semantic search**: All 5 test queries returned correct matches (>0.5 cosine)
4. **Confidence tiering**: auto/fuzzy/manual thresholds working correctly
5. **Schema SQL**: 7/7 structural checks passed (extensions, table, indexes, function)

---

## Deployment Instructions

### Option A: Automated Deployment (requires DB password)

```bash
# Set the database URL (get password from Supabase Dashboard → Settings → Database)
export DATABASE_URL="postgresql://postgres.fokapanhtnlrqlnbzyco:YOUR_DB_PASSWORD@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres"

# Full deployment: schema + data + embeddings
python scripts/deploy_to_supabase.py

# Or step by step:
python scripts/deploy_to_supabase.py --schema-only        # just create tables
python scripts/deploy_to_supabase.py --data-only           # seed data + embeddings
python scripts/deploy_to_supabase.py --verify-only         # verification queries
```

### Option B: Manual Deployment via Supabase SQL Editor

1. Go to https://supabase.com/dashboard/project/fokapanhtnlrqlnbzyco/sql/new
2. Copy and paste the contents of `ml_tools/matching/schema.sql`
3. Click **Run** to create extensions, table, indexes, and the hybrid search function
4. Verify with: `SELECT * FROM pg_extension WHERE extname IN ('vector', 'pg_trgm');`

### Option C: Seed Data via REST API (after schema exists)

After the schema is created (Option A or B), seed data without DB password:

```bash
# Set Supabase credentials (from ChordHub .env.local)
export SUPABASE_URL="https://fokapanhtnlrqlnbzyco.supabase.co"
export SUPABASE_SERVICE_KEY="your-service-key"

# Seed SKUs (REST API)
python scripts/seed_sku_database.py --count 1200
```

Note: The REST API (PostgREST) cannot update the `embedding` vector column —
that requires direct DB access. Use Option A for embeddings.

---

## Usage Examples

### Initialize and search

```python
from ml_tools.matching import SKURepository, EmbeddingService, EmbeddingConfig

# 1. Initialize embedding service (load saved TF-IDF model)
svc = EmbeddingService.load("data/sku_master/tfidf_model.pkl")

# 2. Connect to database
repo = SKURepository(db_url="postgresql://...")

# 3. Semantic search
query_vec = svc.embed_one("ปูนซีเมนต์ผสม")
results = repo.vector_search(query_vec, limit=5)

# 4. Fuzzy search
results = repo.fuzzy_search("cement SCG", limit=5)

# 5. Hybrid search (best of both)
results = repo.hybrid_search(
    query_embedding=svc.embed_one("safety helmet"),
    query_text="safety helmet",
    limit=10,
    weight_semantic=0.7,
    weight_fuzzy=0.3,
)
```

### Adding New Embedding Backends

```python
# Sentence-Transformers (multilingual, better quality)
config = EmbeddingConfig(
    backend="sentence_transformers",
    model_name="paraphrase-multilingual-MiniLM-L12-v2",
    dimensions=384,
)
svc = EmbeddingService(config)

# OpenAI (best quality, requires API key)
config = EmbeddingConfig(
    backend="openai",
    model_name="text-embedding-3-small",
    dimensions=1536,
)
svc = EmbeddingService(config)
```
