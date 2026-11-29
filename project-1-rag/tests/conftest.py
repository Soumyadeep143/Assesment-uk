"""Test doubles live here only. The application never imports them."""
import hashlib
import json

import numpy as np
import pytest

from app.config import Settings
from app.services.llm import LLMClient
from app.services.rag_service import RAGService
from app.services.vector_store import tokenize


class HashEmbedder:
    """Deterministic bag-of-words vectors: shared words give higher cosine similarity."""
    name = "test-hash-embedder"

    def _one(self, text):
        v = np.zeros(256, dtype="float32")
        for w in tokenize(text):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1
        return v / (np.linalg.norm(v) or 1)

    def embed_documents(self, texts):
        return np.vstack([self._one(t) for t in texts])

    def embed_query(self, text):
        return self._one(text)


class ScriptedProvider:
    """Returns queued replies in order. An Exception instance in the queue is raised."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, system, user):
        self.calls.append((system, user))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


def llm_with(*replies, retries=2) -> LLMClient:
    return LLMClient(ScriptedProvider(*replies), max_retries=retries, sleep=lambda _: None)


def answer(text, quote, source=1, **extra):
    return {"answerable": True, "answer": f"{text} [{source}]", "citations": [source],
            "quotes": [{"source": source, "text": quote}], **extra}


@pytest.fixture
def make_service(tmp_path):
    def _make(llm=None, **overrides):
        overrides.setdefault("persist_index", False)
        overrides.setdefault("min_similarity", 0.2)
        overrides.setdefault("index_dir", tmp_path / "index")
        settings = Settings(_env_file=None, **overrides)
        return RAGService(settings, HashEmbedder(), llm or LLMClient(None, not_configured_reason="no key"))
    return _make
