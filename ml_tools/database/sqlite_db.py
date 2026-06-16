import sqlite3
import json
import logging
import numpy as np
from typing import List, Dict, Any, Optional
from .base import BaseDatabase

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class LocalSQLiteDatabase(BaseDatabase):
    \"\"\"
    A local SQLite implementation with in-memory NumPy vector search.
    \"\"\"

    def __init__(self, db_path: str = \"local_procurement.db\"):
        self.db_path = db_path
        self.conn: Optional[sqlite3.Connection] = None
        self.connect()

    def connect(self) -> None:
        try:
            self.conn = sqlite3.connect(self.db_path)
            self._create_tables()
            logger.info(f\"Connected to SQLite database at {self.db_path}\")
        except sqlite3.Error as e:
            logger.error(f\"Failed to connect to SQLite: {e}\")
            raise

    def _create_tables(self) -> None:
        with self.conn:
            self.conn.execute(\"\"\"
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    metadata TEXT,
                    embedding BLOB
                )
            \"\"\")
            # Index for basic keyword search
            self.conn.execute(\"CREATE INDEX IF NOT EXISTS idx_content ON documents(content)\")

    def save_document(self, content: str, metadata: Dict[str, Any], vector: List[float]) -> str:
        try:
            vector_blob = np.array(vector, dtype=np.float32).tobytes()
            metadata_json = json.dumps(metadata)
            
            with self.conn:
                cursor = self.conn.execute(
                    \"INSERT INTO documents (content, metadata, embedding) VALUES (?, ?, ?)\",
                    (content, metadata_json, vector_blob)
                )
                doc_id = str(cursor.lastrowid)
                logger.info(f\"Saved document with ID: {doc_id}\")
                return doc_id
        except Exception as e:
            logger.error(f\"Error saving document: {e}\")
            raise

    def _cosine_similarity(self, v1: np.ndarray, v2: np.ndarray) -> float:
        dot_product = np.dot(v1, v2)
        norm_v1 = np.linalg.norm(v1)
        norm_v2 = np.linalg.norm(v2)
        if norm_v1 == 0 or norm_v2 == 0:
            return 0.0
        return float(dot_product / (norm_v1 * norm_v2))

    def hybrid_search(self, query_text: str, query_vector: List[float], top_k: int = 5) -> List[Dict[str, Any]]:
        \"\"\"
        Hybrid search using RRF (Reciprocal Rank Fusion) to combine SQL LIKE search and NumPy vector search.
        \"\"\"
        try:
            q_vec = np.array(query_vector, dtype=np.float32)
            
            # 1. Vector Search (In-Memory over all documents)
            cursor = self.conn.execute(\"SELECT id, content, metadata, embedding FROM documents\")
            all_docs = cursor.fetchall()
            
            vector_results = []
            for row in all_docs:
                doc_id, content, meta, blob = row
                doc_vec = np.frombuffer(blob, dtype=np.float32)
                score = self._cosine_similarity(q_vec, doc_vec)
                vector_results.append({
                    \"id\": doc_id,
                    \"content\": content,
                    \"metadata\": json.loads(meta),
                    \"vector_score\": score
                })
            
            # Sort by vector score
            vector_results.sort(key=lambda x: x[\"vector_score\"], reverse=True)
            
            # 2. Keyword Search (SQL LIKE)
            keyword_cursor = self.conn.execute(
                \"SELECT id FROM documents WHERE content LIKE ?\", 
                (f\"%{query_text}%\",)
            )
            keyword_ids = [row[0] for row in keyword_cursor.fetchall()]
            
            # 3. Simple Hybrid Logic / RRF
            # For simplicity, we'll give a boost if it appears in keyword search
            combined_results = []
            for doc in vector_results:
                final_score = doc[\"vector_score\"]
                if doc[\"id\"] in keyword_ids:
                    final_score += 0.5  # Simple boost for keyword match
                
                doc[\"combined_score\"] = final_score
                combined_results.append(doc)

            combined_results.sort(key=lambda x: x[\"combined_score\"], reverse=True)
            return combined_results[:top_k]

        except Exception as e:
            logger.error(f\"Error during hybrid search: {e}\")
            return []

    def close(self):
        if self.conn:
            self.conn.close()
            logger.info(\"Closed SQLite connection.\")
