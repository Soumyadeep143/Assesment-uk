"""Candidate ranking (dense / BM25 / hybrid RRF), optional reranking, relevance gate, context selection."""
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from .vector_store import VectorStore

RRF_K = 60
CANDIDATES = 20


@dataclass
class Hit:
    chunk: dict
    similarity: float                 # cosine similarity of query and chunk
    rank_score: float                 # score of the ranking method used (not comparable across methods)
    rerank_score: Optional[float] = None


@dataclass
class Retrieval:
    hits: list[Hit]                   # top-k in rank order
    context: list[Hit]                # what the LLM will see (empty means "abstain")
    best_similarity: float


class Retriever:
    def __init__(self, store: VectorStore, reranker=None):
        self.store, self.reranker = store, reranker

    def retrieve(self, query: str, *, top_k: int, mode: str, min_similarity: float, context_margin: float,
                 max_context_chars: int, doc_ids: Optional[set] = None, rerank: bool = False) -> Retrieval:
        dense = self.store.dense(query, doc_ids)
        similarity = dict(dense)
        if mode == "dense":
            ranked = dense[:CANDIDATES]
        elif mode == "bm25":
            ranked = self.store.bm25(query, doc_ids)[:CANDIDATES]
        else:  # reciprocal rank fusion: combines rankings without having to calibrate their scores
            fused = defaultdict(float)
            for ranking in (dense, self.store.bm25(query, doc_ids)):
                for rank, (i, _) in enumerate(ranking[:CANDIDATES]):
                    fused[i] += 1.0 / (RRF_K + rank + 1)
            ranked = sorted(fused.items(), key=lambda r: -r[1])[:CANDIDATES]

        hits = [Hit(self.store.chunks[i], similarity.get(i, 0.0), score) for i, score in ranked]
        if rerank and self.reranker and hits:
            scores = self.reranker.scores(query, [self.store.embedding_text(h.chunk) for h in hits])
            for hit, score in zip(hits, scores):
                hit.rerank_score = score
            hits.sort(key=lambda h: -h.rerank_score)
        hits = hits[:top_k]

        best = max((h.similarity for h in hits), default=0.0)
        return Retrieval(hits, self._select(hits, best, min_similarity, context_margin, max_context_chars), best)

    @staticmethod
    def _select(hits: list[Hit], best: float, threshold: float, margin: float, budget: int) -> list[Hit]:
        """Gate: abstain unless something clears the threshold. Then keep chunks close to it, within budget.
        The margin keeps a second, slightly weaker passage, which matters for conflicting documents."""
        if best < threshold:
            return []
        selected, used = [], 0
        for hit in hits:
            size = len(hit.chunk["text"])
            if hit.similarity >= threshold - margin and (not selected or used + size <= budget):
                selected.append(hit)
                used += size
        return selected
