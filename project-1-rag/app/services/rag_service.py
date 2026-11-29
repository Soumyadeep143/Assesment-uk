"""Business logic: ingestion and question answering. Knows nothing about HTTP."""
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Optional

from ..config import Settings
from ..errors import DocumentNotFound, DuplicateDocument, EmptyIndex, LLMError, UnreadableDocument
from ..models.schemas import Citation, DocumentInfo, QueryRequest, QueryResponse, RetrievedChunk
from . import chunking, loaders
from .generator import generate_answer, rewrite_question
from .grounding import find_conflicts
from .llm import LLMClient
from .retriever import Hit, Retrieval, Retriever
from .vector_store import VectorStore

log = logging.getLogger("rag.service")

NOT_FOUND = "I could not find the answer to that in the uploaded documents."
MAX_SESSIONS = 500


class RAGService:
    def __init__(self, settings: Settings, embedder, llm: LLMClient, reranker=None):
        self.settings, self.llm = settings, llm
        self.store = VectorStore(embedder, settings.index_dir if settings.persist_index else None,
                                 {"chunk_size": settings.chunk_size, "chunk_overlap": settings.chunk_overlap})
        self.retriever = Retriever(self.store, reranker)
        self._history: OrderedDict[str, list[tuple[str, str]]] = OrderedDict()
        self._ingest_lock = threading.Lock()

    # ------------------------------------------------------------- documents
    def ingest(self, filename: str, data: bytes) -> DocumentInfo:
        filename = loaders.safe_name(filename)
        s = self.settings
        pages = loaders.extract(filename, data, s.max_file_mb, s.max_pdf_pages)
        chunks = chunking.chunk_pages(pages, s.chunk_size, s.chunk_overlap)
        if not chunks:
            raise UnreadableDocument(f"'{filename}' has no usable text after cleaning.")
        digest = hashlib.sha256(data).hexdigest()
        with self._ingest_lock:
            for doc in self.store.documents.values():
                if doc["sha256"] == digest:
                    raise DuplicateDocument(f"'{filename}' has the same content as '{doc['filename']}'.")
                if doc["filename"] == filename:
                    raise DuplicateDocument(f"A different document named '{filename}' exists. "
                                            "Delete it first or rename the file.")
            doc = {"doc_id": digest[:12], "filename": filename, "sha256": digest, "pages": len(pages),
                   "size_bytes": len(data), "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            started = time.perf_counter()
            self.store.add_document(doc, chunks)
            log.info("indexed %s: %d chunks in %.2fs", filename, len(chunks), time.perf_counter() - started)
        return DocumentInfo(**self.store.documents[doc["doc_id"]])

    def list_documents(self) -> list[DocumentInfo]:
        return [DocumentInfo(**d) for d in self.store.documents.values()]

    def delete(self, doc_id: str) -> None:
        if doc_id not in self.store.documents:
            raise DocumentNotFound(f"No document with id '{doc_id}'.")
        self.store.delete_document(doc_id)

    def clear_history(self, session_id: str) -> None:
        self._history.pop(session_id, None)

    # ------------------------------------------------------------- questions
    def retrieve(self, question: str, request: Optional[QueryRequest] = None) -> Retrieval:
        s, r = self.settings, request
        pick = lambda value, default: default if value is None else value
        return self.retriever.retrieve(
            question,
            top_k=pick(r and r.top_k, s.top_k),
            mode=pick(r and r.retrieval_mode, s.retrieval_mode),
            min_similarity=pick(r.min_similarity if r else None, s.min_similarity),
            context_margin=s.context_margin, max_context_chars=s.max_context_chars,
            doc_ids=set(r.doc_ids) if r and r.doc_ids else None,
            rerank=pick(r.rerank if r else None, s.rerank_enabled))

    def query(self, request: QueryRequest) -> QueryResponse:
        question = request.question.strip()
        if not question:
            raise UnreadableDocument("The question is blank.")
        if not self.store.chunks:
            raise EmptyIndex("No documents are indexed yet. Upload a PDF or TXT file first.")
        unknown = set(request.doc_ids or []) - set(self.store.documents)
        if unknown:
            raise DocumentNotFound(f"Unknown document id(s): {sorted(unknown)}")

        history = self._history.get(request.session_id, [])
        warnings: list[str] = []
        standalone, warning = rewrite_question(self.llm, question, history) if self.llm.configured else \
            (f"{history[-1][0]} {question}" if history else question, None)
        if warning:
            warnings.append(warning)

        found = self.retrieve(standalone, request)
        response = self._answer(standalone, found, warnings, request.doc_ids)
        log.info("query status=%s reason=%s best_similarity=%.3f context=%d",
                 response.status, response.abstention_reason, found.best_similarity, len(found.context))

        if response.status != "llm_unavailable" and self.settings.max_history_turns:
            turns = (history + [(standalone, response.answer)])[-self.settings.max_history_turns:]
            self._history[request.session_id] = turns
            self._history.move_to_end(request.session_id)
            while len(self._history) > MAX_SESSIONS:
                self._history.popitem(last=False)
        return response

    def _answer(self, question: str, found: Retrieval, warnings: list[str],
                doc_filter: Optional[list[str]]) -> QueryResponse:
        allowed = set(doc_filter) if doc_filter else None

        def visible(hit: Hit) -> list[dict]:
            return [s for s in hit.chunk["sources"] if allowed is None or s["doc_id"] in allowed]

        def cite(n: int, hit: Hit) -> Citation:
            first, *others = visible(hit)
            return Citation(source=n, filename=first["filename"], page=first["page"], section=first["section"],
                            snippet=hit.chunk["text"][:300], similarity=round(hit.similarity, 3),
                            also_in=[f"{s['filename']} p.{s['page']}" for s in others])

        used = {h.chunk["chunk_id"] for h in found.context}
        trace = [RetrievedChunk(filename=visible(h)[0]["filename"], page=visible(h)[0]["page"],
                                section=visible(h)[0]["section"], similarity=round(h.similarity, 3),
                                rerank_score=h.rerank_score, used_as_context=h.chunk["chunk_id"] in used)
                 for h in found.hits]
        base = {"standalone_question": question, "retrieved": trace, "warnings": warnings}

        if not found.context:
            return QueryResponse(status="not_found", answer=NOT_FOUND,
                                 abstention_reason="no_relevant_passage", **base)
        conflicts = find_conflicts([(visible(h)[0]["filename"], h.chunk["text"]) for h in found.context])
        try:
            out, valid, problems = generate_answer(self.llm, question, found.context)
        except LLMError as exc:
            warnings.append(exc.message)
            return QueryResponse(status="llm_unavailable",
                                 answer="The language model is unavailable. The most relevant passages are listed "
                                        "so you can read them directly.",
                                 citations=[cite(n, h) for n, h in enumerate(found.context, 1)],
                                 conflicts=conflicts, **base)
        if not out.answerable:
            return QueryResponse(status="not_found", answer=NOT_FOUND,
                                 abstention_reason="model_found_no_answer", **base)
        if problems:
            warnings.append("The generated answer was withheld: it " + "; it ".join(problems) + ".")
            return QueryResponse(status="not_found", answer=NOT_FOUND,
                                 abstention_reason="failed_validation", **base)
        if out.conflict:
            conflicts = [out.conflict] + conflicts
        return QueryResponse(status="answered", answer=out.answer,
                             citations=[cite(n, found.context[n - 1]) for n in valid],
                             conflicts=conflicts, **base)
