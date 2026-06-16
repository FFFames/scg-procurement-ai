"""
EmbeddingService — pluggable text embeddings for SKU semantic search.

Backends (selected via EmbeddingConfig.backend):
  1. tfidf               — sklearn TF-IDF + TruncatedSVD (zero external deps, works offline)
  2. sentence_transformers — local transformer model (all-MiniLM-L6-v2 / multilingual)
  3. openai              — OpenAI text-embedding-3-small/large (requires API key)
  4. gemini              — Google Gemini text-embedding (requires API key)

Design:
  - fit(corpus)   → train the TF-IDF vocabulary / SVD (tfidf backend only)
  - embed(texts)  → generate embeddings for a list of texts
  - embed_one(text) → convenience single-text wrapper

All backends produce L2-normalized float32 vectors of `dimensions` size,
compatible with pgvector cosine distance (<=>).
"""
from __future__ import annotations

import logging
import os
from typing import List, Optional, Union

import numpy as np

from ml_tools.matching.models import EmbeddingBackend, EmbeddingConfig

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Generate text embeddings for SKU names using a pluggable backend.

    Usage (TF-IDF / offline):
        svc = EmbeddingService(EmbeddingConfig(backend="tfidf"))
        svc.fit([sku.search_text for sku in skus])
        vectors = svc.embed([sku.search_text for sku in skus])

    Usage (sentence-transformers):
        svc = EmbeddingService(EmbeddingConfig(
            backend="sentence_transformers",
            model_name="paraphrase-multilingual-MiniLM-L12-v2",
        ))
        vectors = svc.embed(texts)  # no fit() needed
    """

    def __init__(self, config: Optional[EmbeddingConfig] = None):
        self.config = config or EmbeddingConfig()
        self._backend = self._resolve_backend()
        self._fitted = False
        # Backend-specific state
        self._tfidf_vectorizer = None
        self._svd = None
        self._st_model = None
        self._api_key = None

    # -----------------------------------------------------------------------
    # Backend resolution
    # -----------------------------------------------------------------------

    def _resolve_backend(self) -> str:
        """Determine the actual backend, with graceful fallback."""
        requested = self.config.backend

        if requested == EmbeddingBackend.TFIDF.value:
            return "tfidf"

        if requested == EmbeddingBackend.SENTENCE_TRANSFORMERS.value:
            try:
                import sentence_transformers  # noqa: F401
                return "sentence_transformers"
            except ImportError:
                logger.warning(
                    "sentence_transformers not available — falling back to tfidf. "
                    "Install with: pip install sentence-transformers"
                )
                return "tfidf"

        if requested == EmbeddingBackend.OPENAI.value:
            key = os.environ.get("OPENAI_API_KEY")
            if key:
                self._api_key = key
                return "openai"
            logger.warning("OPENAI_API_KEY not set — falling back to tfidf")
            return "tfidf"

        if requested == EmbeddingBackend.GEMINI.value:
            key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if key:
                self._api_key = key
                return "gemini"
            logger.warning("GEMINI_API_KEY not set — falling back to tfidf")
            return "tfidf"

        logger.warning("Unknown backend %r — falling back to tfidf", requested)
        return "tfidf"

    # -----------------------------------------------------------------------
    # Fit (TF-IDF only)
    # -----------------------------------------------------------------------

    def fit(self, corpus: List[str]) -> "EmbeddingService":
        """
        Train the TF-IDF vectorizer and SVD on the given corpus.

        Only needed for the tfidf backend. Other backends ignore this call.

        Args:
            corpus: list of search_text strings from all SKUs.

        Returns:
            self (for chaining).
        """
        if self._backend != "tfidf":
            logger.info("fit() called for backend=%s (no-op)", self._backend)
            self._fitted = True
            return self

        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.decomposition import TruncatedSVD

        logger.info(
            "Fitting TF-IDF vectorizer: word_ngrams=%s char_ngrams=%s max_features=%d",
            self.config.tfidf_ngram_range,
            self.config.tfidf_char_ngram_range,
            self.config.tfidf_max_features,
        )

        # Combine word + character n-gram TF-IDF for better Thai support.
        # Character n-grams handle Thai script (no word boundaries) while
        # word n-grams capture English/mixed terms.
        self._tfidf_vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=self.config.tfidf_char_ngram_range,
            max_features=self.config.tfidf_max_features,
            sublinear_tf=True,
            strip_accents=None,   # preserve Thai characters
            lowercase=True,
        )

        tfidf_matrix = self._tfidf_vectorizer.fit_transform(corpus)
        actual_features = tfidf_matrix.shape[1]
        n_components = min(self.config.dimensions, actual_features - 1)
        if n_components < 1:
            n_components = 1

        logger.info(
            "TF-IDF matrix: %d samples × %d features → SVD → %d components",
            tfidf_matrix.shape[0], actual_features, n_components,
        )

        self._svd = TruncatedSVD(
            n_components=n_components,
            random_state=42,
            algorithm="randomized",
        )
        self._svd.fit(tfidf_matrix)
        self._fitted = True
        logger.info("EmbeddingService fitted: %d-dim output", n_components)
        return self

    # -----------------------------------------------------------------------
    # Embed
    # -----------------------------------------------------------------------

    def embed(self, texts: Union[str, List[str]]) -> np.ndarray:
        """
        Generate embeddings for one or more texts.

        Args:
            texts: a single string or a list of strings.

        Returns:
            np.ndarray of shape (n, dimensions) with float32, L2-normalized rows.
        """
        single = isinstance(texts, str)
        if single:
            texts = [texts]

        if self._backend == "tfidf":
            vectors = self._embed_tfidf(texts)
        elif self._backend == "sentence_transformers":
            vectors = self._embed_sentence_transformers(texts)
        elif self._backend == "openai":
            vectors = self._embed_openai(texts)
        elif self._backend == "gemini":
            vectors = self._embed_gemini(texts)
        else:
            raise RuntimeError(f"Unknown backend: {self._backend}")

        vectors = vectors.astype(np.float32)

        # Clean up numerical artifacts from SVD (NaN/Inf → 0)
        vectors = np.nan_to_num(vectors, nan=0.0, posinf=0.0, neginf=0.0)

        if self.config.normalize:
            # L2 normalize each row for cosine distance compatibility
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            vectors = vectors / norms

        return vectors[0] if single else vectors

    def embed_one(self, text: str) -> np.ndarray:
        """Convenience: embed a single text, return 1-D array."""
        return self.embed(text)

    @property
    def dimensions(self) -> int:
        """Actual output dimensionality."""
        if self._backend == "tfidf" and self._svd is not None:
            # sklearn TruncatedSVD stores fitted components in components_
            return self._svd.components_.shape[0]
        if self._backend == "sentence_transformers" and self._st_model is not None:
            return self._st_model.get_sentence_embedding_dimension()
        return self.config.dimensions

    @property
    def backend_name(self) -> str:
        return self._backend

    # -----------------------------------------------------------------------
    # Backend implementations
    # -----------------------------------------------------------------------

    def _embed_tfidf(self, texts: List[str]) -> np.ndarray:
        if not self._fitted or self._svd is None:
            raise RuntimeError(
                "TF-IDF backend requires fit() before embed(). "
                "Call svc.fit(corpus) first."
            )
        tfidf_matrix = self._tfidf_vectorizer.transform(texts)
        reduced = self._svd.transform(tfidf_matrix)
        return reduced

    def _embed_sentence_transformers(self, texts: List[str]) -> np.ndarray:
        if self._st_model is None:
            from sentence_transformers import SentenceTransformer
            model_name = self.config.model_name or "paraphrase-multilingual-MiniLM-L12-v2"
            logger.info("Loading sentence-transformers model: %s", model_name)
            self._st_model = SentenceTransformer(model_name)

        embeddings = self._st_model.encode(
            texts,
            convert_to_numpy=True,
            show_progress_bar=False,
            batch_size=64,
        )
        return embeddings

    def _embed_openai(self, texts: List[str]) -> np.ndarray:
        import urllib.request
        import json

        model = self.config.model_name or "text-embedding-3-small"
        url = "https://api.openai.com/v1/embeddings"
        all_vectors = []

        # Batch in groups of 100 (OpenAI limit)
        for i in range(0, len(texts), 100):
            batch = texts[i:i + 100]
            payload = json.dumps({"input": batch, "model": model}).encode()
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read())
            batch_vectors = [item["embedding"] for item in data["data"]]
            all_vectors.extend(batch_vectors)

        return np.array(all_vectors)

    def _embed_gemini(self, texts: List[str]) -> np.ndarray:
        import urllib.request
        import json

        model = self.config.model_name or "text-embedding-004"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
        all_vectors = []

        for i in range(0, len(texts), 100):
            batch = texts[i:i + 100]
            payload = json.dumps({
                "requests": [
                    {"model": f"models/{model}", "content": {"parts": [{"text": t}]}}
                    for t in batch
                ]
            }).encode()
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "x-goog-api-key": self._api_key,
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read())
            batch_vectors = [item["values"] for item in data["embeddings"]]
            all_vectors.extend(batch_vectors)

        return np.array(all_vectors)

    # -----------------------------------------------------------------------
    # Serialization
    # -----------------------------------------------------------------------

    def save(self, path: str):
        """Save TF-IDF vectorizer + SVD to disk (tfidf backend only)."""
        if self._backend != "tfidf":
            logger.warning("save() only supported for tfidf backend")
            return
        import pickle
        state = {
            "config": self.config.model_dump(),
            "vectorizer": self._tfidf_vectorizer,
            "svd": self._svd,
            "dimensions": self.dimensions,
        }
        with open(path, "wb") as f:
            pickle.dump(state, f)
        logger.info("Saved embedding model to %s", path)

    @classmethod
    def load(cls, path: str) -> "EmbeddingService":
        """Load a saved TF-IDF model from disk."""
        import pickle
        with open(path, "rb") as f:
            state = pickle.load(f)
        svc = cls(EmbeddingConfig(**state["config"]))
        svc._tfidf_vectorizer = state["vectorizer"]
        svc._svd = state["svd"]
        svc._fitted = True
        return svc
