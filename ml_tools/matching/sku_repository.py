"""
SKURepository — OOP data-access layer for the sku_master table.

Supports two transport modes:
  1. psycopg2   — direct PostgreSQL connection (preferred for DDL + bulk ops)
  2. rest       — Supabase REST/PostgREST API (for environments without direct DB access)

Provides:
  - create_schema()    → execute schema.sql (psycopg2 only)
  - upsert(sku)        → insert or update a single SKU
  - bulk_upsert(skus)  → batch insert/update (psycopg2 uses COPY; rest uses POST)
  - get_by_code(code)  → exact lookup
  - vector_search(vec, limit)   → pgvector cosine similarity
  - fuzzy_search(text, limit)   → pg_trgm similarity
  - hybrid_search(vec, text)    → weighted combination
  - count() / list_all()        → introspection
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

from ml_tools.matching.models import SKU, SearchResult

logger = logging.getLogger(__name__)

# Default location of the schema SQL
_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


class SKURepository:
    """
    Data-access object for the sku_master table.

    Args:
        connection_string: PostgreSQL URI (psycopg2 mode).
            If None, tries env var DATABASE_URL or SUPABASE_DB_URL.
        supabase_url: Supabase project URL (rest mode).
        supabase_key: Supabase service-role or anon key (rest mode).
        mode: "psycopg2" or "rest". Auto-detected if None.
    """

    def __init__(
        self,
        connection_string: Optional[str] = None,
        supabase_url: Optional[str] = None,
        supabase_key: Optional[str] = None,
        mode: Optional[str] = None,
    ):
        self.connection_string = (
            connection_string
            or os.environ.get("DATABASE_URL")
            or os.environ.get("SUPABASE_DB_URL")
        )
        self.supabase_url = supabase_url or os.environ.get("SUPABASE_URL") or os.environ.get("VITE_SUPABASE_URL")
        self.supabase_key = supabase_key or os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("STRIPE_SUPABASE_SERVICE_KEY")

        # Auto-detect mode
        if mode is None:
            if self.connection_string:
                mode = "psycopg2"
            elif self.supabase_url and self.supabase_key:
                mode = "rest"
            else:
                mode = "offline"  # no connection — data stays in memory/files

        self.mode = mode
        self._conn = None  # psycopg2 connection (lazy)
        logger.info("SKURepository initialized: mode=%s", self.mode)

    # -----------------------------------------------------------------------
    # Connection management
    # -----------------------------------------------------------------------

    @property
    def conn(self):
        """Lazy psycopg2 connection."""
        if self._conn is None or self._conn.closed:
            if self.mode != "psycopg2":
                raise RuntimeError("psycopg2 connection not available in rest/offline mode")
            import psycopg2
            self._conn = psycopg2.connect(self.connection_string)
            self._conn.autocommit = True
            logger.info("Connected to PostgreSQL")
        return self._conn

    def close(self):
        if self._conn and not self._conn.closed:
            self._conn.close()
            logger.info("PostgreSQL connection closed")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # -----------------------------------------------------------------------
    # Schema
    # -----------------------------------------------------------------------

    def create_schema(self, schema_path: Optional[str] = None):
        """
        Execute schema.sql to create tables, extensions, indexes, and functions.

        Only available in psycopg2 mode (requires DDL privileges).
        """
        if self.mode != "psycopg2":
            raise RuntimeError(
                "create_schema() requires psycopg2 mode (direct DB connection). "
                "Run schema.sql manually in the Supabase SQL Editor."
            )
        path = Path(schema_path) if schema_path else _SCHEMA_PATH
        sql = path.read_text(encoding="utf-8")
        with self.conn.cursor() as cur:
            cur.execute(sql)
        logger.info("Schema applied from %s", path)

    # -----------------------------------------------------------------------
    # CRUD — psycopg2 mode
    # -----------------------------------------------------------------------

    def _sku_to_row(self, sku: SKU) -> dict:
        """Convert SKU model to a dict suitable for DB insertion."""
        return {
            "sku_code": sku.sku_code,
            "name_th": sku.name_th,
            "name_en": sku.name_en,
            "search_text": sku.search_text,
            "category": sku.category,
            "subcategory": sku.subcategory,
            "brand": sku.brand,
            "unit": sku.unit,
            "unit_price": sku.unit_price,
            "spec": sku.spec,
            "barcode": sku.barcode,
            "is_active": sku.is_active,
        }

    def upsert(self, sku: SKU) -> bool:
        """Insert or update a single SKU. Returns True on success."""
        if self.mode == "psycopg2":
            return self._upsert_psycopg2(sku)
        elif self.mode == "rest":
            return self._upsert_rest(sku)
        else:
            raise RuntimeError("No database connection (offline mode)")

    def _upsert_psycopg2(self, sku: SKU) -> bool:
        row = self._sku_to_row(sku)
        cols = ", ".join(row.keys())
        placeholders = ", ".join(["%s"] * len(row))
        updates = ", ".join(f"{k} = EXCLUDED.{k}" for k in row if k != "sku_code")
        sql = (
            f"INSERT INTO sku_master ({cols}) VALUES ({placeholders}) "
            f"ON CONFLICT (sku_code) DO UPDATE SET {updates}"
        )
        with self.conn.cursor() as cur:
            cur.execute(sql, list(row.values()))
        return True

    def _upsert_rest(self, sku: SKU) -> bool:
        import urllib.request
        row = self._sku_to_row(sku)
        url = f"{self.supabase_url}/rest/v1/sku_master"
        data = json.dumps(row).encode()
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "apikey": self.supabase_key,
                "Authorization": f"Bearer {self.supabase_key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return resp.status in (200, 201)

    # -----------------------------------------------------------------------
    # Bulk operations
    # -----------------------------------------------------------------------

    def bulk_upsert(self, skus: Sequence[SKU], batch_size: int = 500) -> int:
        """
        Bulk insert/update SKUs.

        Returns the number of rows written.
        """
        if self.mode == "psycopg2":
            return self._bulk_upsert_psycopg2(skus, batch_size)
        elif self.mode == "rest":
            return self._bulk_upsert_rest(skus, batch_size)
        else:
            raise RuntimeError("No database connection (offline mode)")

    def _bulk_upsert_psycopg2(self, skus: Sequence[SKU], batch_size: int) -> int:
        total = 0
        rows = [self._sku_to_row(s) for s in skus]
        cols = list(rows[0].keys())
        col_str = ", ".join(cols)
        placeholders = ", ".join(["%s"] * len(cols))
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "sku_code")
        sql = (
            f"INSERT INTO sku_master ({col_str}) VALUES ({placeholders}) "
            f"ON CONFLICT (sku_code) DO UPDATE SET {updates}"
        )

        with self.conn.cursor() as cur:
            for i in range(0, len(rows), batch_size):
                batch = rows[i:i + batch_size]
                values = [tuple(r[c] for c in cols) for r in batch]
                cur.executemany(sql, values)
                total += len(batch)
                logger.info("Bulk upsert: %d/%d rows", total, len(rows))
        return total

    def _bulk_upsert_rest(self, skus: Sequence[SKU], batch_size: int) -> int:
        import urllib.request
        total = 0
        url = f"{self.supabase_url}/rest/v1/sku_master"
        rows = [self._sku_to_row(s) for s in skus]

        for i in range(0, len(rows), batch_size):
            batch = rows[i:i + batch_size]
            data = json.dumps(batch).encode()
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "apikey": self.supabase_key,
                    "Authorization": f"Bearer {self.supabase_key}",
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates,return=minimal",
                },
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                if resp.status in (200, 201):
                    total += len(batch)
                    logger.info("REST bulk upsert: %d/%d rows", total, len(rows))
        return total

    # -----------------------------------------------------------------------
    # Update embeddings
    # -----------------------------------------------------------------------

    def update_embedding(self, sku_code: str, embedding: np.ndarray) -> bool:
        """Update the embedding vector for a single SKU."""
        vec_str = "[" + ",".join(f"{v:.8f}" for v in embedding) + "]"
        if self.mode == "psycopg2":
            with self.conn.cursor() as cur:
                cur.execute(
                    "UPDATE sku_master SET embedding = %s::vector WHERE sku_code = %s",
                    (vec_str, sku_code),
                )
            return True
        elif self.mode == "rest":
            import urllib.request
            url = f"{self.supabase_url}/rest/v1/sku_master?sku_code=eq.{sku_code}"
            data = json.dumps({"embedding": vec_str}).encode()
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "apikey": self.supabase_key,
                    "Authorization": f"Bearer {self.supabase_key}",
                    "Content-Type": "application/json",
                    "Prefer": "return=minimal",
                },
                method="PATCH",
            )
            with urllib.request.urlopen(req) as resp:
                return resp.status in (200, 204)
        else:
            raise RuntimeError("No database connection (offline mode)")

    def bulk_update_embeddings(
        self, sku_codes: Sequence[str], embeddings: np.ndarray, batch_size: int = 100
    ) -> int:
        """Update embeddings for multiple SKUs. Returns count of updated rows."""
        total = 0
        for i in range(0, len(sku_codes), batch_size):
            batch_codes = sku_codes[i:i + batch_size]
            batch_vecs = embeddings[i:i + batch_size]
            for code, vec in zip(batch_codes, batch_vecs):
                self.update_embedding(code, vec)
                total += 1
            logger.info("Embedding update: %d/%d", total, len(sku_codes))
        return total

    # -----------------------------------------------------------------------
    # Search — pgvector
    # -----------------------------------------------------------------------

    def vector_search(
        self,
        query_embedding: np.ndarray,
        limit: int = 10,
        category_filter: Optional[str] = None,
    ) -> List[SearchResult]:
        """
        Semantic search via pgvector cosine similarity.

        Returns results sorted by similarity (highest first).
        """
        vec_str = "[" + ",".join(f"{v:.8f}" for v in query_embedding) + "]"

        if self.mode == "psycopg2":
            cat_clause = "AND category = %s" if category_filter else ""
            params = [vec_str, limit]
            if category_filter:
                params.insert(1, category_filter)

            sql = f"""
                SELECT sku_code, name_th, name_en, category, subcategory, unit,
                       unit_price, brand, spec, barcode, is_active, search_text,
                       1.0 - (embedding <=> %s::vector) AS similarity,
                       embedding <=> %s::vector AS distance
                FROM sku_master
                WHERE is_active = TRUE AND embedding IS NOT NULL
                {cat_clause}
                ORDER BY embedding <=> %s::vector
                LIMIT %s
            """
            # Fix param order: vector appears 3 times
            params = [vec_str, vec_str]
            if category_filter:
                params.append(category_filter)
            params.append(vec_str)
            params.append(limit)

            with self.conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
            return self._rows_to_results(rows, "semantic")
        else:
            raise RuntimeError("vector_search requires psycopg2 mode")

    # -----------------------------------------------------------------------
    # Search — pg_trgm fuzzy
    # -----------------------------------------------------------------------

    def fuzzy_search(
        self,
        query_text: str,
        limit: int = 10,
        threshold: float = 0.1,
    ) -> List[SearchResult]:
        """
        Fuzzy text search via pg_trgm similarity.

        Args:
            query_text: text to match (Thai or English).
            limit: max results.
            threshold: minimum similarity (pg_trgm.similarity_threshold).
        """
        if self.mode == "psycopg2":
            sql = """
                SELECT sku_code, name_th, name_en, category, subcategory, unit,
                       unit_price, brand, spec, barcode, is_active, search_text,
                       similarity(search_text, %s) AS similarity,
                       NULL AS distance
                FROM sku_master
                WHERE is_active = TRUE
                  AND search_text %% %s
                ORDER BY similarity DESC
                LIMIT %s
            """
            with self.conn.cursor() as cur:
                cur.execute(sql, (query_text, query_text, limit))
                rows = cur.fetchall()
            return self._rows_to_results(rows, "fuzzy")
        else:
            raise RuntimeError("fuzzy_search requires psycopg2 mode")

    # -----------------------------------------------------------------------
    # Hybrid search
    # -----------------------------------------------------------------------

    def hybrid_search(
        self,
        query_embedding: Optional[np.ndarray] = None,
        query_text: Optional[str] = None,
        limit: int = 10,
        weight_semantic: float = 0.7,
        weight_fuzzy: float = 0.3,
        category_filter: Optional[str] = None,
    ) -> List[SearchResult]:
        """
        Hybrid search combining vector cosine similarity and trigram fuzzy matching.

        Uses the hybrid_sku_search() SQL function for optimal single-query performance.
        Falls back to client-side merge if the function is unavailable.
        """
        if self.mode != "psycopg2":
            raise RuntimeError("hybrid_search requires psycopg2 mode")

        vec_str = None
        if query_embedding is not None:
            vec_str = "[" + ",".join(f"{v:.8f}" for v in query_embedding) + "]"

        # Try the server-side hybrid function first
        try:
            sql = """
                SELECT * FROM hybrid_sku_search(
                    query_embedding := %s::vector,
                    query_text := %s,
                    match_count := %s,
                    weight_semantic := %s,
                    weight_fuzzy := %s,
                    category_filter := %s
                )
            """
            with self.conn.cursor() as cur:
                cur.execute(sql, (
                    vec_str, query_text, limit,
                    weight_semantic, weight_fuzzy, category_filter,
                ))
                rows = cur.fetchall()
            return self._hybrid_rows_to_results(rows)
        except Exception as e:
            logger.warning("hybrid_sku_search() failed (%s), using client-side merge", e)
            return self._client_side_hybrid(
                query_embedding, query_text, limit,
                weight_semantic, weight_fuzzy, category_filter,
            )

    def _client_side_hybrid(
        self, query_embedding, query_text, limit,
        weight_semantic, weight_fuzzy, category_filter,
    ) -> List[SearchResult]:
        """Fallback: run vector + fuzzy separately, merge client-side."""
        results_map = {}

        if query_embedding is not None:
            sem_results = self.vector_search(query_embedding, limit * 3, category_filter)
            for r in sem_results:
                results_map[r.sku.sku_code] = {
                    "sku": r.sku, "semantic": r.score, "fuzzy": 0.0,
                }

        if query_text is not None:
            fuz_results = self.fuzzy_search(query_text, limit * 3)
            for r in fuz_results:
                if r.sku.sku_code in results_map:
                    results_map[r.sku.sku_code]["fuzzy"] = r.score
                else:
                    results_map[r.sku.sku_code] = {
                        "sku": r.sku, "semantic": 0.0, "fuzzy": r.score,
                    }

        merged = []
        for code, data in results_map.items():
            combined = weight_semantic * data["semantic"] + weight_fuzzy * data["fuzzy"]
            merged.append(SearchResult(
                sku=data["sku"],
                score=min(combined, 1.0),
                match_method="hybrid",
            ))

        merged.sort(key=lambda r: r.score, reverse=True)
        return merged[:limit]

    # -----------------------------------------------------------------------
    # Introspection
    # -----------------------------------------------------------------------

    def count(self) -> int:
        """Count active SKUs in the table."""
        if self.mode == "psycopg2":
            with self.conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM sku_master WHERE is_active = TRUE")
                return cur.fetchone()[0]
        elif self.mode == "rest":
            import urllib.request
            url = f"{self.supabase_url}/rest/v1/sku_master?select=id&is_active=eq.TRUE"
            req = urllib.request.Request(url, headers={
                "apikey": self.supabase_key,
                "Authorization": f"Bearer {self.supabase_key}",
                "Prefer": "count=exact",
                "Range": "0-0",
            })
            with urllib.request.urlopen(req) as resp:
                content_range = resp.headers.get("Content-Range", "*/0")
                total = content_range.split("/")[-1]
                return int(total)
        else:
            raise RuntimeError("No database connection (offline mode)")

    def get_by_code(self, sku_code: str) -> Optional[SKU]:
        """Fetch a single SKU by its code."""
        if self.mode == "psycopg2":
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT sku_code, name_th, name_en, category, subcategory, "
                    "unit, unit_price, brand, spec, barcode, is_active, search_text "
                    "FROM sku_master WHERE sku_code = %s",
                    (sku_code,),
                )
                row = cur.fetchone()
            if row is None:
                return None
            return self._row_to_sku(row)
        elif self.mode == "rest":
            import urllib.request
            url = f"{self.supabase_url}/rest/v1/sku_master?sku_code=eq.{sku_code}&select=*"
            req = urllib.request.Request(url, headers={
                "apikey": self.supabase_key,
                "Authorization": f"Bearer {self.supabase_key}",
            })
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read())
            if not data:
                return None
            return self._dict_to_sku(data[0])
        else:
            raise RuntimeError("No database connection (offline mode)")

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    @staticmethod
    def _row_to_sku(row) -> SKU:
        return SKU(
            sku_code=row[0], name_th=row[1], name_en=row[2],
            category=row[3], subcategory=row[4], unit=row[5],
            unit_price=float(row[6]), brand=row[7], spec=row[8],
            barcode=row[9], is_active=row[10], search_text=row[11],
        )

    @staticmethod
    def _dict_to_sku(d: dict) -> SKU:
        return SKU(
            sku_code=d["sku_code"], name_th=d["name_th"], name_en=d["name_en"],
            category=d["category"], subcategory=d.get("subcategory"),
            unit=d["unit"], unit_price=float(d["unit_price"]),
            brand=d.get("brand"), spec=d.get("spec"),
            barcode=d.get("barcode"), is_active=d.get("is_active", True),
            search_text=d.get("search_text"),
        )

    def _rows_to_results(self, rows, method: str) -> List[SearchResult]:
        results = []
        for row in rows:
            sku = self._row_to_sku(row[:12])
            score = float(row[12]) if row[12] is not None else 0.0
            distance = float(row[13]) if len(row) > 13 and row[13] is not None else None
            results.append(SearchResult(
                sku=sku, score=min(max(score, 0.0), 1.0),
                distance=distance, match_method=method,
            ))
        return results

    def _hybrid_rows_to_results(self, rows) -> List[SearchResult]:
        """Convert hybrid_sku_search() output to SearchResult list."""
        results = []
        for row in rows:
            # hybrid_sku_search returns: sku_code, name_th, name_en, category,
            # unit, unit_price, semantic_score, fuzzy_score, combined_score
            sku = SKU(
                sku_code=row[0], name_th=row[1], name_en=row[2],
                category=row[3], unit=row[4], unit_price=float(row[5]),
            )
            combined = float(row[8]) if len(row) > 8 and row[8] is not None else 0.0
            results.append(SearchResult(
                sku=sku, score=min(max(combined, 0.0), 1.0),
                match_method="hybrid",
            ))
        return results
