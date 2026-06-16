"""
Hybrid search pipeline for SKU matching.

Provides:
  - models: Pydantic schemas (SKU, EmbeddingConfig, SearchResult)
  - sku_repository: OOP repository for CRUD + vector/fuzzy search
  - embedding_service: Pluggable text embeddings (TF-IDF, sentence-transformers, OpenAI)
"""
from ml_tools.matching.models import SKU, EmbeddingConfig, SearchResult, MatchResult
from ml_tools.matching.sku_repository import SKURepository
from ml_tools.matching.embedding_service import EmbeddingService

__all__ = [
    "SKU",
    "EmbeddingConfig",
    "SearchResult",
    "MatchResult",
    "SKURepository",
    "EmbeddingService",
]
