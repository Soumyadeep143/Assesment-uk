"""FAISS vector store with chunk metadata, duplicate handling, BM25 and persistence.

`IndexFlatIP` is exact search; with normalised vectors the score is cosine similarity. The index
is rebuilt from the stored vectors after a deletion, which is cheap at this scale.
"""
import hashlib
import json
import logging
import math
import re
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import faiss
import numpy as np

from ..errors import IndexMismatch

log = logging.getLogger("rag.store")

STOPWORDS = set("a an and are as at be been but by can could did do does for from had has have how i if in is it "
                "its may me my of on or our shall should so that the their them then there these they this those "
                "to was we were what when where which who whom why will with would you your".split())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in words if w not in STOPWORDS]


def normalised_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()


class VectorStore:
    def __init__(self, embedder, index_dir: Optional[Path] = None, config: Optional[dict] = None):
        self.embedder, self.index_dir = embedder, index_dir
        self.config = config or {}        # chunking settings, recorded with the index
        self.documents: dict[str, dict] = {}
        self.chunks: list[dict] = []
        self._vectors = np.zeros((0, 0), dtype="float32")
        self._lock = threading.RLock()
        self._rebuild()
        if index_dir:
            self._load()

    # ---------------------------------------------------------------- writes
    def add_document(self, doc: dict, chunks: list[dict]) -> int:
        """Index a document's chunks. A chunk whose normalised text already exists is not stored
        twice; the new location is added to that chunk's `sources`. Returns duplicates merged."""
        with self._lock:
            by_hash = {c["hash"]: c for c in self.chunks}
            new, merged = [], []
            for position, chunk in enumerate(chunks):
                source = {"doc_id": doc["doc_id"], "filename": doc["filename"],
                          "page": chunk["page"], "section": chunk["section"]}
                digest = normalised_hash(chunk["text"])
                if digest in by_hash:
                    merged.append((by_hash[digest], source))
                    continue
                record = {"chunk_id": f"{doc['doc_id']}:{position}", "hash": digest,
                          "text": chunk["text"], "sources": [source]}
                by_hash[digest] = record
                new.append(record)
            # Embed first: if this fails, nothing has been mutated.
            vectors = self.embedder.embed_documents([self.embedding_text(c) for c in new]) if new else None
            for record, source in merged:
                record["sources"].append(source)
            if new:
                self.chunks.extend(new)
                self._vectors = vectors if not self._vectors.size else np.vstack([self._vectors, vectors])
            self.documents[doc["doc_id"]] = {**doc, "chunk_count": len(chunks), "duplicate_chunks": len(merged)}
            self._rebuild()
            self._save()
            return len(merged)

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            keep = []
            for i, chunk in enumerate(self.chunks):
                chunk["sources"] = [s for s in chunk["sources"] if s["doc_id"] != doc_id]
                if chunk["sources"]:
                    keep.append(i)
            self.chunks = [self.chunks[i] for i in keep]
            self._vectors = self._vectors[keep] if keep else np.zeros((0, 0), dtype="float32")
            self.documents.pop(doc_id, None)
            self._rebuild()
            self._save()

    @staticmethod
    def embedding_text(chunk: dict) -> str:
        section = chunk["sources"][0]["section"]
        return f"{section}\n{chunk['text']}" if section else chunk["text"]

    def _rebuild(self) -> None:
        if len(self.chunks):
            index = faiss.IndexFlatIP(self._vectors.shape[1])
            index.add(self._vectors)
        else:
            index = None
        self._index = index
        self._tf = [Counter(tokenize(self.embedding_text(c))) for c in self.chunks]
        self._df = Counter(w for tf in self._tf for w in tf)
        self._avg_len = (sum(sum(tf.values()) for tf in self._tf) / len(self._tf)) if self._tf else 0.0

    # ----------------------------------------------------------------- reads
    def _allowed(self, i: int, doc_ids: Optional[set]) -> bool:
        return doc_ids is None or any(s["doc_id"] in doc_ids for s in self.chunks[i]["sources"])

    def dense(self, query: str, doc_ids: Optional[set] = None) -> list[tuple[int, float]]:
        """All chunks ranked by cosine similarity (metadata filter applied afterwards, so it is exact)."""
        with self._lock:
            if self._index is None:
                return []
            scores, ids = self._index.search(self.embedder.embed_query(query)[None, :], len(self.chunks))
            return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0 and self._allowed(i, doc_ids)]

    def bm25(self, query: str, doc_ids: Optional[set] = None, k1: float = 1.5, b: float = 0.75) -> list[tuple[int, float]]:
        with self._lock:
            terms, n, results = set(tokenize(query)), len(self.chunks), []
            for i, tf in enumerate(self._tf):
                if not self._allowed(i, doc_ids):
                    continue
                length, score = sum(tf.values()), 0.0
                for w in terms:
                    if w in tf:
                        idf = math.log(1 + (n - self._df[w] + 0.5) / (self._df[w] + 0.5))
                        score += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * length / self._avg_len))
                if score > 0:
                    results.append((i, score))
            return sorted(results, key=lambda r: -r[1])

    # ----------------------------------------------------------- persistence
    def _save(self) -> None:
        if not self.index_dir:
            return
        self.index_dir.mkdir(parents=True, exist_ok=True)
        meta = {"embedding_model": self.embedder.name,
                "dimension": int(self._vectors.shape[1]) if self._vectors.size else 0,
                **self.config, "documents": self.documents, "chunks": self.chunks}
        with open(self.index_dir / "vectors.tmp", "wb") as handle:
            np.save(handle, self._vectors)
        (self.index_dir / "meta.tmp").write_text(json.dumps(meta), encoding="utf-8")
        (self.index_dir / "vectors.tmp").replace(self.index_dir / "vectors.npy")
        (self.index_dir / "meta.tmp").replace(self.index_dir / "meta.json")

    def _load(self) -> None:
        """Load the saved index, or raise. Starting empty here would let the next upload overwrite it."""
        meta_path, vector_path = self.index_dir / "meta.json", self.index_dir / "vectors.npy"
        if not meta_path.exists() and not vector_path.exists():
            return
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            vectors = np.load(vector_path, allow_pickle=False)
            model, documents, chunks = meta["embedding_model"], meta["documents"], meta["chunks"]
            if len(vectors) != len(chunks):
                raise ValueError("vector and chunk counts differ")
        except (OSError, EOFError, ValueError, KeyError) as exc:
            raise IndexMismatch(
                f"The saved index in {self.index_dir} is incomplete or damaged ({type(exc).__name__}). It was left "
                "untouched. Restore it from a backup, move the folder away to start fresh, or run "
                "'python reindex.py' if only vectors.npy is affected.") from exc
        if model != self.embedder.name:
            raise IndexMismatch(
                f"The saved index in {self.index_dir} was built with '{model}', but EMBEDDING_MODEL is "
                f"'{self.embedder.name}'. It was left untouched. Set EMBEDDING_MODEL back, or run "
                "'python reindex.py' to review and then rebuild it.")
        dimension = meta.get("dimension")
        if chunks and dimension and dimension != vectors.shape[1]:
            raise IndexMismatch(f"The saved index records {dimension} dimensions but holds {vectors.shape[1]}. "
                                "It was left untouched; run 'python reindex.py'.")
        for key, value in self.config.items():
            if key in meta and meta[key] != value:
                log.warning("index was built with %s=%s (now %s); existing chunks keep the old value until "
                            "documents are re-uploaded", key, meta[key], value)
        self.documents, self.chunks, self._vectors = documents, chunks, vectors
        self._rebuild()


def reindex(index_dir: Path, embedder, confirm: bool = False) -> dict:
    """Re-embed a saved index with another model. Without `confirm` nothing is written. With it, the
    old files are copied to a backup folder first."""
    meta_path = index_dir / "meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        chunks = meta["chunks"]
        old_model = meta["embedding_model"]
    except (OSError, ValueError, KeyError) as exc:
        raise IndexMismatch(f"Cannot reindex: {meta_path} is missing or unreadable.") from exc
    report = {"from": old_model, "to": embedder.name, "documents": len(meta["documents"]),
              "chunks": len(chunks), "changed": False, "backup": None}
    if not confirm:
        return report
    # Embed first: if the model fails, nothing on disk has changed.
    vectors = (embedder.embed_documents([VectorStore.embedding_text(c) for c in chunks]) if chunks
               else np.zeros((0, 0), dtype="float32"))
    backup = index_dir / f"backup-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    backup.mkdir()
    for name in ("meta.json", "vectors.npy"):
        if (index_dir / name).exists():
            (backup / name).write_bytes((index_dir / name).read_bytes())
    store = VectorStore(embedder, None, {k: meta[k] for k in ("chunk_size", "chunk_overlap") if k in meta})
    store.index_dir = index_dir
    store.documents, store.chunks, store._vectors = meta["documents"], chunks, vectors
    store._save()
    return {**report, "changed": True, "backup": str(backup)}
