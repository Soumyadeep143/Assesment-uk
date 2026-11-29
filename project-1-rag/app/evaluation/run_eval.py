"""Evaluation harness. Every number it prints is measured in the run; nothing is hand-entered.

  python -m app.evaluation.run_eval retrieval     # no LLM needed: ranking methods, chunk sizes, models, gate
  python -m app.evaluation.run_eval calibrate     # similarity threshold from dev + calibration queries only
  python -m app.evaluation.run_eval compare       # keyword, semantic, hybrid, hybrid+rerank: ranking and latency
  python -m app.evaluation.run_eval edge          # edge-case files
  python -m app.evaluation.run_eval answers       # end-to-end answers; needs a configured LLM
      [--mode dense|bm25|hybrid] [--rerank] [--tag NAME] [--ambiguous]
"""
import argparse
import json
import math
import platform
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ..config import ROOT, Settings
from ..errors import AppError
from ..models.schemas import QueryRequest
from ..services.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder
from ..services.llm import LLMClient, build_llm
from ..services.rag_service import RAGService

DOCS, EDGE, REPORTS = ROOT / "data" / "sample_docs", ROOT / "data" / "edge_cases", ROOT / "reports"
QUERIES = json.loads((ROOT / "data" / "eval_queries.json").read_text(encoding="utf-8"))
CALIBRATION = json.loads((ROOT / "data" / "calibration_queries.json").read_text(encoding="utf-8"))
_EMBEDDERS: dict = {}
METHODS = [("keyword", "bm25", False), ("semantic", "dense", False), ("hybrid", "hybrid", False),
           ("hybrid+rerank", "hybrid", True)]


def embedder(name: str):
    if name not in _EMBEDDERS:
        _EMBEDDERS[name] = SentenceTransformerEmbedder(name)
    return _EMBEDDERS[name]


def build(llm=None, **overrides) -> RAGService:
    settings = Settings(persist_index=False, **overrides)
    service = RAGService(settings, embedder(settings.embedding_model), llm or LLMClient(None),
                         CrossEncoderReranker(settings.reranker_model))
    for path in sorted(DOCS.iterdir()):
        service.ingest(path.name, path.read_bytes())
    return service


def is_relevant(case: dict, chunk: dict) -> bool:
    text = " ".join(chunk["text"].lower().split())         # evidence may span a line break in a PDF
    return (any(s["filename"] in case["files"] for s in chunk["sources"])
            and any(e.lower() in text for e in case["evidence"]))


def retrieval_metrics(service: RAGService, cases: list, *, mode: str, rerank: bool = False) -> dict:
    """hit@k and MRR over answerable cases. Follow-ups are scored on 'setup + question' so that
    ranking methods are compared without involving the LLM rewriter."""
    ranks, misses = [], []
    for case in (c for c in cases if c.get("answerable", True)):
        question = f"{case['setup']} {case['q']}" if "setup" in case else case["q"]
        request = QueryRequest(question=question, retrieval_mode=mode, rerank=rerank, top_k=4)
        hits = service.retrieve(question, request).hits
        rank = next((i + 1 for i, h in enumerate(hits) if is_relevant(case, h.chunk)), None)
        ranks.append(rank)
        if rank != 1:
            misses.append({"id": case["id"], "question": question, "rank_of_first_relevant": rank})
    n = len(ranks)
    return {"queries": n,
            "hit@1": round(sum(r == 1 for r in ranks) / n, 3),
            "hit@4": round(sum(r is not None for r in ranks) / n, 3),
            "mrr@4": round(sum(1 / r for r in ranks if r) / n, 3),
            "not_rank_1": misses}


def gate_metrics(service: RAGService, cases: list, threshold: float) -> dict:
    """Does the similarity gate let answerable queries through and stop unanswerable ones?"""
    passed_answerable = blocked_unanswerable = answerable = unanswerable = 0
    details = []
    for case in cases:
        question = f"{case['setup']} {case['q']}" if "setup" in case else case["q"]
        found = service.retrieve(question, QueryRequest(question=question, min_similarity=threshold))
        passed = bool(found.context)
        if case.get("answerable", True):
            answerable += 1
            passed_answerable += passed
        else:
            unanswerable += 1
            blocked_unanswerable += not passed
        details.append({"id": case["id"], "best_similarity": round(found.best_similarity, 3),
                        "answerable": case.get("answerable", True), "passed_gate": passed})
    return {"threshold": round(threshold, 2),
            "answerable_passed": f"{passed_answerable}/{answerable}",
            "unanswerable_blocked": f"{blocked_unanswerable}/{unanswerable}",
            "balanced_accuracy": round((passed_answerable / answerable + blocked_unanswerable / unanswerable) / 2, 3),
            "details": details}


def question_of(case: dict) -> str:
    return f"{case['setup']} {case['q']}" if "setup" in case else case["q"]


def check_labels(service: RAGService, cases: list) -> None:
    for case in cases:
        if case.get("answerable", True) and not any(is_relevant(case, c) for c in service.store.chunks):
            raise SystemExit(f"Label error: no chunk matches the evidence of {case['id']}")


def cmd_calibrate() -> dict:
    """Choose MIN_SIMILARITY from dev + calibration queries. The test queries are never read here."""
    service = build()
    cases = QUERIES["dev"] + CALIBRATION["queries"]
    check_labels(service, cases)
    pairs, per_query = [], []          # (similarity, relevant) for every query-chunk pair
    for case in cases:
        answerable = case.get("answerable", True)
        scored = [(score, answerable and is_relevant(case, service.store.chunks[i]))
                  for i, score in service.store.dense(case["q"])]
        pairs += scored
        per_query.append({"id": case["id"], "answerable": answerable,
                          "best_any": round(max(s for s, _ in scored), 4),
                          "best_relevant": round(max(s for s, r in scored if r), 4) if answerable else None})

    def spread(values):
        values = sorted(values)
        return {"n": len(values), "min": round(values[0], 3), "median": round(values[len(values) // 2], 3),
                "max": round(values[-1], 3)}

    total_relevant = sum(r for _, r in pairs)
    yes = [q for q in per_query if q["answerable"]]
    no = [q for q in per_query if not q["answerable"]]
    sweep = []
    for step in range(40, 76):
        t = step / 100
        kept = [r for s, r in pairs if s >= t]
        passed = sum(q["best_relevant"] >= t for q in yes)
        blocked = sum(q["best_any"] < t for q in no)
        sweep.append({"threshold": t,
                      "chunk_precision": round(sum(kept) / len(kept), 3) if kept else None,
                      "chunk_recall": round(sum(kept) / total_relevant, 3),
                      "answerable_with_relevant_chunk_kept": f"{passed}/{len(yes)}",
                      "unanswerable_blocked": f"{blocked}/{len(no)}",
                      "balanced_accuracy": round((passed / len(yes) + blocked / len(no)) / 2, 3)})
    lowest = min(q["best_relevant"] for q in yes)
    selected = math.floor((lowest - 0.02) * 100) / 100
    best_balanced = max(sweep, key=lambda r: r["balanced_accuracy"])
    for row in sweep[::3]:
        print(row)
    print("lowest relevant similarity", lowest, "-> selected", selected, "| best balanced accuracy at",
          best_balanced["threshold"], best_balanced["balanced_accuracy"])
    return {"queries": {"answerable": len(yes), "unanswerable": len(no), "chunks": len(service.store.chunks)},
            "rule": "lowest best-relevant similarity over answerable calibration queries, minus 0.02, floored",
            "selected_threshold": selected, "lowest_relevant_similarity": lowest,
            "best_balanced_accuracy_row": best_balanced,
            "similarity_distribution": {"relevant_pairs": spread([s for s, r in pairs if r]),
                                        "irrelevant_pairs": spread([s for s, r in pairs if not r]),
                                        "unanswerable_best": spread([q["best_any"] for q in no])},
            "sweep": sweep, "per_query": per_query}


def cmd_compare(repeats: int = 5) -> dict:
    """The four retrieval methods on identical documents and test queries. No LLM."""
    service = build()
    store, retriever, s = service.store, service.retriever, service.settings
    cases = [c for c in QUERIES["test"] if c.get("answerable", True)]
    check_labels(service, cases)

    def rank(mode, rerank, query):
        if mode == "bm25":
            return [store.chunks[i] for i, _ in store.bm25(query)[:4]]
        if mode == "dense":
            return [store.chunks[i] for i, _ in store.dense(query)[:4]]
        return [h.chunk for h in retriever.retrieve(
            query, top_k=4, mode=mode, min_similarity=-1.0, context_margin=s.context_margin,
            max_context_chars=s.max_context_chars, rerank=rerank).hits]

    result = {}
    for name, mode, rerank in METHODS:
        try:
            rank(mode, rerank, "warm up")
        except AppError as exc:
            result[name] = {"unavailable": exc.message}
            continue
        times, rows = [], []
        for case in cases:
            for _ in range(repeats):
                started = time.perf_counter()
                hits = rank(mode, rerank, question_of(case))
                times.append((time.perf_counter() - started) * 1000)
            relevant = sum(is_relevant(case, c) for c in store.chunks)
            flags = [is_relevant(case, c) for c in hits]
            rows.append({"id": case["id"], "relevant_chunks": relevant, "ranks_relevant": flags})
        n, times = len(rows), sorted(times)
        metrics = {}
        for k in (1, 3, 4):
            metrics[f"precision@{k}"] = round(sum(sum(r["ranks_relevant"][:k]) / k for r in rows) / n, 3)
            metrics[f"recall@{k}"] = round(sum(sum(r["ranks_relevant"][:k]) / r["relevant_chunks"]
                                               for r in rows) / n, 3)
        metrics["mrr@4"] = round(sum(next((1 / (i + 1) for i, f in enumerate(r["ranks_relevant"]) if f), 0)
                                     for r in rows) / n, 3)
        metrics["latency_ms_median"] = round(times[len(times) // 2], 2)
        metrics["latency_ms_p95"] = round(times[int(len(times) * 0.95)], 2)
        metrics["missed_at_4"] = [r["id"] for r in rows if not any(r["ranks_relevant"])]
        result[name] = {**metrics, "per_query": rows}
        print(name, {k: v for k, v in metrics.items()})
    return {"queries": len(cases), "chunks": len(store.chunks), "repeats": repeats, "methods": result}


def cmd_retrieval() -> dict:
    test = QUERIES["test"]
    service = build()
    result = {"chunks_indexed": len(service.store.chunks), "ranking_methods": {}}
    for name, mode, rerank in [("dense", "dense", False), ("bm25", "bm25", False),
                               ("hybrid_rrf", "hybrid", False), ("hybrid_rrf+rerank", "hybrid", True)]:
        started = time.perf_counter()
        result["ranking_methods"][name] = retrieval_metrics(service, test, mode=mode, rerank=rerank)
        result["ranking_methods"][name]["seconds_total"] = round(time.perf_counter() - started, 2)
    result["embedding_models"] = {}
    for model in ["BAAI/bge-small-en-v1.5", "sentence-transformers/all-MiniLM-L6-v2"]:
        m = retrieval_metrics(build(embedding_model=model), test, mode="dense")
        result["embedding_models"][model] = {k: m[k] for k in ("hit@1", "hit@4", "mrr@4")}
    result["chunk_sizes"] = {}
    for size, overlap in [(300, 50), (600, 100), (900, 150), (1500, 200)]:
        s = build(chunk_size=size, chunk_overlap=overlap)
        m = retrieval_metrics(s, test, mode="hybrid")
        result["chunk_sizes"][f"{size}/{overlap}"] = {"chunks": len(s.store.chunks),
                                                      **{k: m[k] for k in ("hit@1", "hit@4", "mrr@4")}}
    result["gate_on_test"] = gate_metrics(service, test, service.settings.min_similarity)
    return result


def cmd_edge(stand_in: bool = False) -> list:
    if stand_in:      # ingestion checks only; ranking quality plays no part in them
        from tests.conftest import HashEmbedder
        _EMBEDDERS[Settings().embedding_model] = HashEmbedder()
    service = build()
    rows = []
    for path in sorted(EDGE.iterdir()):
        try:
            info = service.ingest(path.name, path.read_bytes())
            outcome = f"accepted: {info.chunk_count} chunks, {info.duplicate_chunks} duplicate chunks"
        except AppError as exc:
            outcome = f"rejected HTTP {exc.status_code} {exc.code}: {exc.message}"
        rows.append({"file": path.name, "outcome": outcome})
        print(rows[-1]["file"], "->", outcome)
    return rows


def cmd_answers(delay: float, stand_in: bool = False, mode: str | None = None, rerank: bool = False,
                ambiguous: bool = False) -> dict:
    settings = Settings(persist_index=False)
    overrides = {}
    if stand_in:
        # Generation-only check for machines where the embedding model cannot be downloaded: BM25 ranking,
        # gate effectively off, word-hashing vectors from the test suite. NOT a measure of retrieval.
        from tests.conftest import HashEmbedder
        _EMBEDDERS[settings.embedding_model] = HashEmbedder()
        overrides = {"retrieval_mode": "bm25", "min_similarity": 0.0}
    llm = build_llm(settings)
    if not llm.configured:
        raise SystemExit(f"Cannot run answer evaluation: {llm.not_configured_reason}")
    if mode:
        overrides["retrieval_mode"] = mode
    if rerank:
        overrides["rerank_enabled"] = True
    service = build(llm=llm, **overrides)
    rows = []
    cases = QUERIES["test"] + ([{**c, "type": "ambiguous", "answerable": None} for c in CALIBRATION["ambiguous"]]
                               if ambiguous else [])
    for case in cases:
        session = case["id"]
        if "setup" in case:
            service.query(QueryRequest(question=case["setup"], session_id=session))
            time.sleep(delay)
        started = time.perf_counter()
        response = service.query(QueryRequest(question=case["q"], session_id=session))
        elapsed = time.perf_counter() - started
        answerable = case.get("answerable", True)
        row = {"id": case["id"], "type": case["type"], "question": case["q"], "answerable": answerable,
               "status": response.status, "abstention_reason": response.abstention_reason,
               "answer": response.answer, "standalone_question": response.standalone_question,
               "citations": [f"{c.filename} p.{c.page}" for c in response.citations],
               "conflicts": response.conflicts, "warnings": response.warnings, "seconds": round(elapsed, 2),
               "retrieved": [{"file": h.filename, "page": h.page, "section": h.section, "similarity": h.similarity,
                              "rerank_score": h.rerank_score, "used": h.used_as_context} for h in response.retrieved]}
        if response.status == "llm_unavailable":
            row["outcome"] = "llm_error"
        elif answerable is None:
            row["outcome"] = f"ambiguous_{response.status}"           # judged by reading, not scored
        elif not answerable:
            row["outcome"] = "correct_abstention" if response.status == "not_found" else "FALSE_ANSWER"
        elif response.status != "answered":
            row["outcome"] = "FALSE_REFUSAL"
        else:
            text = response.answer.lower()
            row["answer_contains_expected"] = all(any(x.lower() in text for x in g) for g in case["answer_all"])
            row["all_citations_from_gold_files"] = all(c.filename in case["files"] for c in response.citations)
            row["some_citation_from_gold_file"] = any(c.filename in case["files"] for c in response.citations)
            row["conflict_reported"] = bool(response.conflicts)
            cited = [chunk for c in response.citations for chunk in service.store.chunks
                     if chunk["text"][:300] == c.snippet]
            row["citations_total"] = len(response.citations)
            row["citations_to_evidence_chunk"] = sum(is_relevant(case, chunk) for chunk in cited)
            row["outcome"] = "answered"
        rows.append(row)
        print(row["id"], row["outcome"], row.get("answer_contains_expected", ""), f"{row['seconds']}s")
        time.sleep(delay)

    def count(pred, base):
        return f"{sum(1 for r in base if pred(r))}/{len(base)}"

    usable = [r for r in rows if r["outcome"] != "llm_error"]
    yes = [r for r in usable if r["answerable"] is True]
    no = [r for r in usable if r["answerable"] is False]
    answered = [r for r in yes if r["outcome"] == "answered"]
    summary = {
        "llm_errors": count(lambda r: r["outcome"] == "llm_error", rows),
        "answer_correct_keyword_check": count(lambda r: r.get("answer_contains_expected", False), yes),
        "false_refusals": count(lambda r: r["outcome"] == "FALSE_REFUSAL", yes),
        "false_answers_on_unanswerable": count(lambda r: r["outcome"] == "FALSE_ANSWER", no),
        "answered_with_gold_citation": count(lambda r: r["some_citation_from_gold_file"], answered),
        "answered_with_only_gold_citations": count(lambda r: r["all_citations_from_gold_files"], answered),
        "withheld_by_validator": count(lambda r: r["abstention_reason"] == "failed_validation", rows),
        "citations_pointing_to_evidence_chunk": f"{sum(r['citations_to_evidence_chunk'] for r in answered)}/"
                                                f"{sum(r['citations_total'] for r in answered)}",
    }
    print(json.dumps(summary, indent=2))
    return {"model": f"{settings.llm_provider}:{settings.llm_model}", "summary": summary, "cases": rows,
            "retrieval": "STAND-IN: BM25 + test embedder, gate off" if stand_in else
            {"embedding_model": settings.embedding_model, "mode": service.settings.retrieval_mode,
             "rerank": service.settings.rerank_enabled, "min_similarity": service.settings.min_similarity},
            "note": "Keyword checks are a proxy. Faithfulness needs the manual review described in the report."}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["retrieval", "calibrate", "compare", "edge", "answers"])
    parser.add_argument("--delay", type=float, default=4.0, help="pause between LLM calls (free-tier limits)")
    parser.add_argument("--stand-in-embedder", action="store_true", help="answers and edge only")
    parser.add_argument("--mode", choices=["dense", "bm25", "hybrid"])
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--ambiguous", action="store_true")
    parser.add_argument("--tag", default="", help="suffix for the report file name")
    args = parser.parse_args()
    if args.stand_in_embedder and args.command not in ("answers", "edge"):
        parser.error("retrieval and calibrate measure the real model; no stand-in is allowed")
    try:
        if args.command == "answers":
            result = cmd_answers(args.delay, args.stand_in_embedder, args.mode, args.rerank, args.ambiguous)
        elif args.command == "edge":
            result = cmd_edge(args.stand_in_embedder)
        else:
            result = {"retrieval": cmd_retrieval, "calibrate": cmd_calibrate,
                      "compare": cmd_compare}[args.command]()
    except AppError as exc:
        raise SystemExit(exc.message)
    settings = Settings()
    output = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "python": platform.python_version(), "platform": platform.platform(),
              "settings": {"embedding_model": settings.embedding_model, "chunk_size": settings.chunk_size,
                           "chunk_overlap": settings.chunk_overlap, "min_similarity": settings.min_similarity},
              "result": result}
    REPORTS.mkdir(exist_ok=True)
    suffix = "_standin_retrieval" if args.stand_in_embedder else (f"_{args.tag}" if args.tag else "")
    if args.stand_in_embedder:
        output["settings"] = {"note": "stand-in retrieval, see result.retrieval", "chunk_size": settings.chunk_size,
                              "chunk_overlap": settings.chunk_overlap}
    path = REPORTS / f"eval_{args.command}{suffix}.json"
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("saved", path)


if __name__ == "__main__":
    main()
