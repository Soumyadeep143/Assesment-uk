"""Sentence Transformers embeddings and the optional cross-encoder reranker (lazy loaded)."""
from typing import Protocol

import numpy as np

from ..errors import ModelUnavailable

# Instruction prefixes some retrieval models expect on the query side only.
QUERY_PREFIXES = {"BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: "}


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


def load_local(kind, model_name: str):
    """Load from the local cache only, so startup never hangs on a download."""
    try:
        return kind(model_name, device="cpu", local_files_only=True)
    except Exception as exc:  # the libraries raise OSError, ValueError and others for the same problem
        raise ModelUnavailable(
            f"Model '{model_name}' is not available locally ({type(exc).__name__}). "
            "From project-1-rag run: python download_models.py  (then: python download_models.py --check)") from exc


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer
        self.name = model_name
        self._model = load_local(SentenceTransformer, model_name)
        self._prefix = QUERY_PREFIXES.get(model_name, "")

    def _encode(self, texts: list[str]) -> np.ndarray:
        # Normalised vectors make inner product equal to cosine similarity.
        return np.asarray(self._model.encode(texts, normalize_embeddings=True, batch_size=32,
                                             show_progress_bar=False), dtype="float32")

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._encode(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._encode([self._prefix + text])[0]


class CrossEncoderReranker:
    def __init__(self, model_name: str):
        self.name, self._model = model_name, None

    def scores(self, query: str, passages: list[str]) -> list[float]:
        if self._model is None:
            from sentence_transformers import CrossEncoder
            self._model = load_local(CrossEncoder, self.name)
        return [float(s) for s in self._model.predict([(query, p) for p in passages], show_progress_bar=False)]
