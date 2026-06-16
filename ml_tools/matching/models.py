"""
Pydantic models for the SKU matching pipeline.

Defines validation schemas for:
  - SKU: individual stock-keeping-unit record
  - EmbeddingConfig: configuration for the embedding backend
  - SearchResult / MatchResult: hybrid search output
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class EmbeddingBackend(str, Enum):
    """Supported embedding generation backends."""
    TFIDF = "tfidf"          # sklearn TF-IDF + TruncatedSVD (no deps beyond sklearn)
    SENTENCE_TRANSFORMERS = "sentence_transformers"
    OPENAI = "openai"
    GEMINI = "gemini"


class IndexType(str, Enum):
    """pgvector index strategies."""
    HNSW = "hnsw"
    IVFFLAT = "ivfflat"


class MatchStrategy(str, Enum):
    """Hybrid matching strategies (Phase 4 routing)."""
    SEMANTIC = "semantic"    # pure vector cosine similarity
    FUZZY = "fuzzy"          # pg_trgm similarity (edit-distance based)
    HYBRID = "hybrid"        # weighted combination


# ---------------------------------------------------------------------------
# Core models
# ---------------------------------------------------------------------------

class SKU(BaseModel):
    """
    A single SKU record in the reference master table.

    Maps 1:1 to the `sku_master` PostgreSQL table.
    """
    sku_code: str = Field(
        ...,
        min_length=3,
        max_length=32,
        description="Unique stock-keeping-unit code, e.g. BLD-CM-001",
        pattern=r"^[A-Z]{2,4}-[A-Z]{2,4}-\d{3,5}$",
    )
    name_th: str = Field(..., min_length=1, description="Item name in Thai")
    name_en: str = Field(..., min_length=1, description="Item name in English")
    category: str = Field(..., min_length=1, description="Primary category (e.g. building_materials)")
    subcategory: Optional[str] = Field(None, description="Sub-category for finer grouping")
    unit: str = Field(..., min_length=1, description="Unit of measure (Thai, e.g. ชิ้น, กล่อง, เมตร)")
    unit_price: float = Field(..., gt=0, description="Unit price in THB")
    brand: Optional[str] = Field(None, description="Brand or manufacturer")
    spec: Optional[str] = Field(None, description="Specification string (size, wattage, etc.)")
    barcode: Optional[str] = Field(None, description="EAN-13 or other barcode")
    is_active: bool = Field(True, description="Whether this SKU is currently orderable")
    search_text: Optional[str] = Field(
        None,
        description="Pre-computed searchable text (name_th + name_en + category + spec). "
                    "Auto-generated if None.",
    )

    model_config = {"use_enum_values": True}

    @model_validator(mode="after")
    def _build_search_text(self):
        if self.search_text is None:
            parts = [self.name_th, self.name_en, self.category]
            if self.subcategory:
                parts.append(self.subcategory)
            if self.brand:
                parts.append(self.brand)
            if self.spec:
                parts.append(self.spec)
            self.search_text = " ".join(parts)
        return self


class EmbeddingConfig(BaseModel):
    """Configuration for the embedding generation pipeline."""
    backend: EmbeddingBackend = Field(
        EmbeddingBackend.TFIDF,
        description="Which embedding backend to use",
    )
    dimensions: int = Field(
        384,
        gt=0,
        le=3072,
        description="Output embedding dimensionality (384=MiniLM, 1536=OpenAI-small)",
    )
    model_name: Optional[str] = Field(
        None,
        description="Model identifier for sentence-transformers / OpenAI / Gemini",
    )
    # TF-IDF specific
    tfidf_ngram_range: tuple = Field((1, 2), description="Word n-gram range for TF-IDF")
    tfidf_char_ngram_range: tuple = Field((2, 4), description="Character n-gram range (Thai support)")
    tfidf_max_features: int = Field(5000, gt=0, description="Max vocabulary size for TF-IDF")
    # Normalisation
    normalize: bool = Field(True, description="L2-normalize output vectors")

    model_config = {"use_enum_values": True}

    @field_validator("model_name")
    @classmethod
    def _validate_model_name(cls, v, info):
        backend = info.data.get("backend")
        if backend == EmbeddingBackend.SENTENCE_TRANSFORMERS.value and not v:
            return "paraphrase-multilingual-MiniLM-L12-v2"
        if backend == EmbeddingBackend.OPENAI.value and not v:
            return "text-embedding-3-small"
        if backend == EmbeddingBackend.GEMINI.value and not v:
            return "text-embedding-004"
        return v


class SearchResult(BaseModel):
    """A single result from vector or fuzzy search."""
    sku: SKU
    score: float = Field(..., ge=0.0, le=1.0, description="Similarity/confidence score [0, 1]")
    distance: Optional[float] = Field(None, description="Raw distance metric (lower=closer)")
    match_method: str = Field(..., description="Which method produced this result")


class MatchResult(BaseModel):
    """
    Hybrid match result combining semantic + fuzzy signals.

    Used by the Phase 4 routing logic:
      - score >= 0.90  → auto-match
      - 0.60–0.90      → fuzzy review
      - < 0.60         → manual HITL
    """
    query_text: str = Field(..., description="Original query text")
    query_sku_code: Optional[str] = Field(None, description="SKU code if provided in query")
    results: List[SearchResult] = Field(default_factory=list, description="Ranked results")
    best_match: Optional[SearchResult] = Field(None, description="Top result (None if no results)")
    combined_score: float = Field(
        0.0,
        ge=0.0,
        le=1.0,
        description="Weighted hybrid score of the best match",
    )
    strategy: MatchStrategy = Field(MatchStrategy.HYBRID)
    confidence_tier: str = Field(
        "manual",
        description="auto | fuzzy | manual (derived from combined_score)",
    )

    model_config = {"use_enum_values": True}

    @model_validator(mode="after")
    def _derive_fields(self):
        if self.results and not self.best_match:
            self.best_match = self.results[0]
            self.combined_score = self.best_match.score
        if self.combined_score >= 0.90:
            self.confidence_tier = "auto"
        elif self.combined_score >= 0.60:
            self.confidence_tier = "fuzzy"
        else:
            self.confidence_tier = "manual"
        return self


class SKUBatch(BaseModel):
    """A batch of SKUs for bulk insert/update operations."""
    skus: List[SKU] = Field(..., min_length=1)
    source: str = Field("synthetic", description="Data source identifier")
    generated_at: datetime = Field(default_factory=datetime.utcnow)
