#!/usr/bin/env python3
"""
Deploy the SKU hybrid search pipeline to Supabase/PostgreSQL.

Requires direct database access (psycopg2) — the REST API cannot execute DDL.

Usage:
    # With DATABASE_URL env var
    DATABASE_URL="postgresql://postgres.fokapanhtnlrqlnbzyco:PASSWORD@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres" \
        python scripts/deploy_to_supabase.py

    # With explicit connection string
    python scripts/deploy_to_supabase.py \
        --db-url "postgresql://postgres.fokapanhtnlrqlnbzyco:PASSWORD@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres"

    # Schema only (skip data seeding)
    python scripts/deploy_to_supabase.py --db-url "..." --schema-only

    # Data only (schema already exists)
    python scripts/deploy_to_supabase.py --db-url "..." --data-only
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

SCHEMA_PATH = PROJECT_ROOT / "ml_tools" / "matching" / "schema.sql"
SKU_JSON = PROJECT_ROOT / "data" / "sku_master" / "sku_master_1200_seed42.json"
EMB_JSON = PROJECT_ROOT / "data" / "sku_master" / "embeddings_tfidf_1200.json"


def deploy_schema(conn):
    """Execute schema.sql — creates extensions, table, indexes, functions."""
    import psycopg2

    logger.info("Reading schema from %s", SCHEMA_PATH)
    sql = SCHEMA_PATH.read_text(encoding="utf-8")

    with conn.cursor() as cur:
        logger.info("Executing DDL (extensions, table, indexes, functions)...")
        cur.execute(sql)
    conn.commit()
    logger.info("Schema deployed successfully.")

    # Verify
    with conn.cursor() as cur:
        cur.execute("SELECT extname FROM pg_extension WHERE extname IN ('vector', 'pg_trgm')")
        exts = [r[0] for r in cur.fetchall()]
        logger.info("Extensions active: %s", exts)

        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'sku_master'")
        table_count = cur.fetchone()[0]
        logger.info("sku_master table exists: %s", table_count > 0)

        cur.execute("""
            SELECT indexname FROM pg_indexes
            WHERE tablename = 'sku_master'
        """)
        indexes = [r[0] for r in cur.fetchall()]
        logger.info("Indexes on sku_master: %s", indexes)


def seed_data(conn):
    """Insert SKU records from JSON into sku_master table."""
    logger.info("Loading SKUs from %s", SKU_JSON)
    with open(SKU_JSON, encoding="utf-8") as f:
        data = json.load(f)
    skus = data["skus"]
    logger.info("Loaded %d SKUs", len(skus))

    # Prepare rows
    cols = [
        "sku_code", "name_th", "name_en", "search_text", "category",
        "subcategory", "brand", "unit", "unit_price", "spec", "barcode", "is_active",
    ]

    with conn.cursor() as cur:
        for i in range(0, len(skus), 200):
            batch = skus[i:i + 200]
            values = []
            for s in batch:
                row = (
                    s["sku_code"], s["name_th"], s["name_en"], s.get("search_text", ""),
                    s["category"], s.get("subcategory"), s.get("brand"),
                    s["unit"], float(s["unit_price"]), s.get("spec"),
                    s.get("barcode"), s.get("is_active", True),
                )
                values.append(row)

            placeholders = ", ".join(["%s"] * len(cols))
            update_cols = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "sku_code")
            sql = (
                f"INSERT INTO sku_master ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT (sku_code) DO UPDATE SET {update_cols}"
            )
            cur.executemany(sql, values)
            logger.info("Seeded %d/%d SKUs", min(i + 200, len(skus)), len(skus))

    conn.commit()
    logger.info("Data seeded: %d SKUs", len(skus))


def update_embeddings(conn):
    """Update embedding vectors from JSON."""
    logger.info("Loading embeddings from %s", EMB_JSON)
    with open(EMB_JSON, encoding="utf-8") as f:
        data = json.load(f)

    embeddings = data["embeddings"]
    logger.info("Loaded %d embeddings (%d-dim)", len(embeddings), data["dimensions"])

    with conn.cursor() as cur:
        for i in range(0, len(embeddings), 100):
            batch = embeddings[i:i + 100]
            for emb in batch:
                vec_str = "[" + ",".join(f"{v:.8f}" for v in emb["vector"]) + "]"
                cur.execute(
                    "UPDATE sku_master SET embedding = %s::vector WHERE sku_code = %s",
                    (vec_str, emb["sku_code"]),
                )
            logger.info("Updated embeddings: %d/%d", min(i + 100, len(embeddings)), len(embeddings))

    conn.commit()
    logger.info("Embeddings updated: %d rows", len(embeddings))


def verify_deployment(conn):
    """Run verification queries against the deployed schema."""
    import numpy as np

    logger.info("--- Deployment Verification ---")

    with conn.cursor() as cur:
        # Row count
        cur.execute("SELECT COUNT(*) FROM sku_master WHERE is_active = TRUE")
        count = cur.fetchone()[0]
        logger.info("Active SKUs: %d", count)

        # Embeddings count
        cur.execute("SELECT COUNT(*) FROM sku_master WHERE embedding IS NOT NULL")
        emb_count = cur.fetchone()[0]
        logger.info("SKUs with embeddings: %d", emb_count)

        # Category breakdown
        cur.execute("""
            SELECT category, COUNT(*) FROM sku_master
            WHERE is_active = TRUE GROUP BY category ORDER BY COUNT(*) DESC
        """)
        for cat, cnt in cur.fetchall():
            logger.info("  %-20s %4d SKUs", cat, cnt)

        # Vector search test
        cur.execute("""
            SELECT sku_code, name_en,
                   1.0 - (embedding <=> embedding) AS self_similarity
            FROM sku_master
            WHERE embedding IS NOT NULL
            ORDER BY sku_code
            LIMIT 1
        """)
        row = cur.fetchone()
        if row:
            logger.info("Vector search sanity: %s → self_similarity=%s", row[0], row[2])

        # Fuzzy search test
        cur.execute("SET pg_trgm.similarity_threshold = 0.1")
        cur.execute("""
            SELECT sku_code, name_en, similarity(search_text, 'cement') AS sim
            FROM sku_master
            WHERE search_text %% 'cement'
            ORDER BY sim DESC
            LIMIT 3
        """)
        results = cur.fetchall()
        logger.info("Fuzzy search 'cement': %d results", len(results))
        for r in results:
            logger.info("  %s | %s | sim=%s", r[0], r[1], r[2])

    logger.info("--- Verification Complete ---")


def main():
    parser = argparse.ArgumentParser(description="Deploy SKU pipeline to Supabase/PostgreSQL")
    parser.add_argument("--db-url", type=str, required=False,
                        help="PostgreSQL connection string")
    parser.add_argument("--schema-only", action="store_true",
                        help="Deploy schema only, skip data")
    parser.add_argument("--data-only", action="store_true",
                        help="Seed data only, schema already exists")
    parser.add_argument("--skip-embeddings", action="store_true",
                        help="Skip embedding update")
    parser.add_argument("--verify-only", action="store_true",
                        help="Run verification queries only")
    args = parser.parse_args()

    import psycopg2
    import os

    db_url = args.db_url or os.environ.get("DATABASE_URL") or os.environ.get("SUPABASE_DB_URL")
    if not db_url:
        logger.error(
            "No database URL provided. Set DATABASE_URL env var or use --db-url.\n"
            "  Connection string format:\n"
            "    postgresql://postgres.fokapanhtnlrqlnbzyco:PASSWORD@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres"
        )
        sys.exit(1)

    logger.info("Connecting to database...")
    conn = psycopg2.connect(db_url, sslmode="require")
    conn.autocommit = False
    logger.info("Connected.")

    try:
        if args.verify_only:
            verify_deployment(conn)
            return

        if not args.data_only:
            deploy_schema(conn)

        if not args.schema_only:
            seed_data(conn)
            if not args.skip_embeddings:
                update_embeddings(conn)

        verify_deployment(conn)
        logger.info("Deployment complete!")
    except Exception as e:
        conn.rollback()
        logger.error("Deployment failed: %s", e)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
