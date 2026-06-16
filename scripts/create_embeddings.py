#!/usr/bin/env python3
"""
Generate embeddings for all SKUs in the reference database.

Reads SKUs from:
  - PostgreSQL/Supabase (if connection available)
  - JSON file (offline fallback, from seed_sku_database.py output)

Generates embeddings using the configured backend (TF-IDF by default),
stores them in:
  - DB (updates sku_master.embedding column)
  - JSON file (always, for offline use and verification)

Usage:
    # From JSON, TF-IDF backend, offline
    python scripts/create_embeddings.py \
        --input data/sku_master/sku_master_1200_seed42.json

    # From DB, sentence-transformers backend
    python scripts/create_embeddings.py \
        --backend sentence_transformers \
        --model paraphrase-multilingual-MiniLM-L12-v2

    # Custom dimensions
    python scripts/create_embeddings.py --dimensions 384 --input <json>
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import List

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.matching.models import EmbeddingConfig, EmbeddingBackend
from ml_tools.matching.embedding_service import EmbeddingService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OUTPUT_DIR = PROJECT_ROOT / "data" / "sku_master"


def load_skus_from_json(path: str) -> tuple[list[dict], list[str]]:
    """Load SKUs from JSON file. Returns (sku_dicts, search_texts)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    skus = data["skus"]
    texts = [s["search_text"] for s in skus]
    return skus, texts


def load_skus_from_db() -> tuple[list[dict], list[str]]:
    """Load SKUs from database. Returns (sku_dicts, search_texts)."""
    from ml_tools.matching.sku_repository import SKURepository

    repo = SKURepository()
    if repo.mode == "offline":
        raise RuntimeError("No DB connection — use --input <json> instead")

    if repo.mode == "psycopg2":
        with repo.conn.cursor() as cur:
            cur.execute(
                "SELECT sku_code, name_th, name_en, category, subcategory, "
                "unit, unit_price, brand, spec, search_text "
                "FROM sku_master WHERE is_active = TRUE"
            )
            rows = cur.fetchall()
        skus = []
        texts = []
        for r in rows:
            sku_dict = {
                "sku_code": r[0], "name_th": r[1], "name_en": r[2],
                "category": r[3], "subcategory": r[4], "unit": r[5],
                "unit_price": float(r[6]), "brand": r[7], "spec": r[8],
                "search_text": r[9],
            }
            skus.append(sku_dict)
            texts.append(r[9])
        repo.close()
        return skus, texts
    else:
        # REST mode — fetch all SKUs
        import urllib.request
        url = f"{repo.supabase_url}/rest/v1/sku_master?select=sku_code,name_th,name_en,category,subcategory,unit,unit_price,brand,spec,search_text&is_active=eq.TRUE"
        all_data = []
        offset = 0
        while True:
            req = urllib.request.Request(
                f"{url}&limit=1000&offset={offset}",
                headers={
                    "apikey": repo.supabase_key,
                    "Authorization": f"Bearer {repo.supabase_key}",
                },
            )
            with urllib.request.urlopen(req) as resp:
                batch = json.loads(resp.read())
            if not batch:
                break
            all_data.extend(batch)
            if len(batch) < 1000:
                break
            offset += 1000

        texts = [d.get("search_text", "") for d in all_data]
        return all_data, texts


def main():
    parser = argparse.ArgumentParser(description="Generate embeddings for SKU database")
    parser.add_argument("--input", type=str, default=None,
                        help="JSON file with SKUs (offline mode). If omitted, reads from DB.")
    parser.add_argument("--backend", type=str, default="tfidf",
                        choices=["tfidf", "sentence_transformers", "openai", "gemini"],
                        help="Embedding backend")
    parser.add_argument("--model", type=str, default=None,
                        help="Model name (for sentence_transformers/openai/gemini)")
    parser.add_argument("--dimensions", type=int, default=384,
                        help="Target embedding dimensions")
    parser.add_argument("--output", type=str, default=None,
                        help="Custom JSON output path for embeddings")
    parser.add_argument("--save-model", type=str, default=None,
                        help="Save fitted TF-IDF model to this path")
    parser.add_argument("--update-db", action="store_true",
                        help="Update embeddings in the database")
    args = parser.parse_args()

    # 1. Load SKUs
    if args.input:
        logger.info("Loading SKUs from %s", args.input)
        skus, texts = load_skus_from_json(args.input)
    else:
        logger.info("Loading SKUs from database")
        skus, texts = load_skus_from_db()

    logger.info("Loaded %d SKUs", len(skus))

    # 2. Configure and fit embedding service
    config = EmbeddingConfig(
        backend=EmbeddingBackend(args.backend),
        dimensions=args.dimensions,
        model_name=args.model,
    )
    svc = EmbeddingService(config)
    logger.info("Embedding backend: %s (dimensions=%d)", svc.backend_name, args.dimensions)

    # TF-IDF needs fitting on the full corpus
    if svc.backend_name == "tfidf":
        t0 = time.time()
        svc.fit(texts)
        logger.info("TF-IDF fitted in %.1fs — actual dimensions: %d",
                     time.time() - t0, svc.dimensions)

    # 3. Generate embeddings in batches
    t0 = time.time()
    batch_size = 200 if svc.backend_name == "tfidf" else 64
    all_embeddings = []

    for i in range(0, len(texts), batch_size):
        batch_texts = texts[i:i + batch_size]
        batch_vecs = svc.embed(batch_texts)
        all_embeddings.append(batch_vecs)
        logger.info("Embedded %d/%d SKUs", min(i + batch_size, len(texts)), len(texts))

    embeddings = np.vstack(all_embeddings)
    elapsed = time.time() - t0
    logger.info(
        "Generated %d embeddings in %.1fs (%.1f ms/embedding)",
        embeddings.shape[0], elapsed, elapsed * 1000 / len(texts),
    )
    logger.info("Embedding shape: %s, dtype: %s", embeddings.shape, embeddings.dtype)

    # Verify L2 normalization
    norms = np.linalg.norm(embeddings, axis=1)
    logger.info(
        "L2 norm stats: min=%.4f, max=%.4f, mean=%.4f (should be ~1.0)",
        norms.min(), norms.max(), norms.mean(),
    )

    # 4. Save embeddings to JSON (always)
    sku_codes = [s["sku_code"] for s in skus]
    output_path = Path(args.output) if args.output else (
        OUTPUT_DIR / f"embeddings_{svc.backend_name}_{len(skus)}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Store as list of {sku_code, embedding} for efficient per-SKU lookup
    embedding_data = {
        "backend": svc.backend_name,
        "model_name": config.model_name,
        "dimensions": int(svc.dimensions),
        "count": len(sku_codes),
        "embeddings": [
            {
                "sku_code": code,
                "vector": embeddings[i].tolist(),
            }
            for i, code in enumerate(sku_codes)
        ],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(embedding_data, f)
    logger.info("Saved embeddings to %s (%.1f MB)",
                output_path, output_path.stat().st_size / 1024 / 1024)

    # 5. Save model (TF-IDF)
    if args.save_model and svc.backend_name == "tfidf":
        svc.save(args.save_model)
        logger.info("Saved TF-IDF model to %s", args.save_model)

    # 6. Update DB if requested
    if args.update_db:
        from ml_tools.matching.sku_repository import SKURepository
        repo = SKURepository()
        if repo.mode == "offline":
            logger.warning("Cannot update DB — no connection. Embeddings saved to JSON only.")
        else:
            logger.info("Updating %d embeddings in DB...", len(sku_codes))
            updated = repo.bulk_update_embeddings(sku_codes, embeddings)
            logger.info("Updated %d/%d embeddings in DB", updated, len(sku_codes))
            repo.close()

    # 7. Quick similarity sanity check
    if len(texts) >= 3:
        logger.info("--- Similarity Sanity Check ---")
        # Compare first SKU with itself (should be ~1.0)
        sim_self = np.dot(embeddings[0], embeddings[0])
        logger.info("Self-similarity (SKU[0] vs SKU[0]): %.4f", sim_self)

        # Find most similar SKU to SKU[0]
        sims = embeddings @ embeddings[0]
        sims[0] = -1  # exclude self
        best_idx = np.argmax(sims)
        logger.info(
            "Most similar to '%s': '%s' (cosine=%.4f)",
            skus[0]["name_en"], skus[best_idx]["name_en"], sims[best_idx],
        )

    logger.info("Done.")


if __name__ == "__main__":
    main()
