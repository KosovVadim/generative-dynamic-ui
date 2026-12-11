"""Embedding providers for RAG indexing and query vectorization."""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    """Interface for text embedding models."""

    dim: int

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape (len(texts), dim)."""
        ...


class LocalHashEmbedder:
    """Fast, zero-dependency multilingual word + char n-gram hash embedder.

    Used for local development, CI, and prototype smoke tests on Python 3.14
    where PyTorch/Qwen3-Embedding wheels may be unavailable.
    """

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        words = re.findall(r"[a-zа-яё0-9]+", text.lower())
        tokens: list[str] = []
        for w in words:
            tokens.append(f"w:{w}")
            if len(w) >= 4:
                for i in range(len(w) - 2):
                    tokens.append(f"c:{w[i:i+3]}")
        return tokens

    def embed(self, texts: list[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            for tok in self._tokenize(text):
                digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
                bucket = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                weight = 1.5 if tok.startswith("w:") else 0.7
                matrix[row_idx, bucket] += sign * weight
            norm = float(np.linalg.norm(matrix[row_idx]))
            if norm > 0.0:
                matrix[row_idx] /= norm
        return matrix


def get_embedder(provider: str = "local") -> Embedder:
    """Factory returning the configured embedder."""
    if provider == "qwen3":
        # Hook for Docker/Linux production environment with sentence-transformers
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

        class _QwenEmbedder:
            def __init__(self) -> None:
                self._model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B")
                self.dim = int(self._model.get_sentence_embedding_dimension())

            def embed(self, texts: list[str]) -> np.ndarray:
                vecs = self._model.encode(texts, normalize_embeddings=True)
                return np.asarray(vecs, dtype=np.float32)

        return _QwenEmbedder()

    return LocalHashEmbedder(dim=512)
