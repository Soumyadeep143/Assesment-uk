# Evaluation report: RAG

Run date: 2026-11-29 · Embeddings: `BAAI/bge-small-en-v1.5` · LLM: `gemini-3.5-flash-lite` · Python 3.11,
Windows 11, CPU only

## Summary
| What | Result |
|---|---|
| Tests (including 3 with the real embedding model) | 99 passed |
| Relevance threshold, calibrated | 0.48 |
| End-to-end, 15 answerable test questions | 15 passed the keyword check, expected file cited 15/15 |
| End-to-end, 5 unanswerable test questions | 0 answered |
| 4 ambiguous questions | all returned "not found"; the system does not ask for clarification |

**Read these with care.** The documents are synthetic (6 files, 17 chunks) and the same AI assistant wrote the code,
the documents, the calibration queries and the test queries. The numbers show the pipeline works on this set; they are
not evidence of quality on real data.

## Data
- `data/eval_queries.json`: 13 development queries and 20 test queries (15 answerable: factual, paraphrase, exact
  term, multi-part, conflict, follow-up; 5 unanswerable).
- `data/calibration_queries.json`: 26 more labelled queries and 4 ambiguous ones.

## 1. Threshold calibration
Command: `run_eval calibrate`. Raw data: `eval_calibrate.json`.

Only the development and calibration queries were used (25 answerable, 14 unanswerable), never the test queries. The
rule was written down before looking at scores: **take the lowest similarity that any answerable question's relevant
chunk reached, subtract 0.02, round down.** It favours not refusing real questions, because the model can still
decline later. That lowest value was 0.501, giving 0.48.

| Best-chunk similarity | min | median | max |
|---|---|---|---|
| Relevant pairs (25) | 0.501 | 0.704 | 0.811 |
| Irrelevant pairs (638) | 0.261 | 0.447 | 0.753 |
| Best chunk for unanswerable questions (14) | 0.397 | 0.583 | 0.744 |

| Threshold | Chunk precision | Chunk recall | Answerable kept | Unanswerable blocked |
|---|---|---|---|---|
| 0.40 | 0.050 | 1.00 | 25/25 | 1/14 |
| 0.45 | 0.075 | 1.00 | 25/25 | 2/14 |
| **0.48 (selected)** | 0.098 | 1.00 | 25/25 | 3/14 |
| 0.50 | 0.134 | 1.00 | 25/25 | 4/14 |
| 0.52 | 0.176 | 0.96 | 24/25 | 6/14 |
| 0.55 | 0.284 | 0.92 | 23/25 | 6/14 |
| 0.59 (best balanced accuracy, 0.741) | 0.477 | 0.84 | 21/25 | 9/14 |
| 0.60 (previous guess) | 0.488 | 0.80 | 20/25 | 9/14 |
| 0.65 | 0.607 | 0.68 | 17/25 | 10/14 |
| 0.70 | 0.722 | 0.52 | 13/25 | 11/14 |

Precision and recall here are over (question, chunk) pairs that pass the threshold. **The two score distributions
overlap, so no threshold separates them.** At 0.48 the gate stops only obvious off-topic questions; abstention by the
model is the main defence. The old value 0.60 would have refused about one answerable question in five.

Check on the test queries, which played no part in the choice: 15/15 answerable passed the gate, 2/5 unanswerable
were blocked.

## 2. Ranking methods on identical documents and queries
Command: `run_eval compare`. 15 answerable test queries, top 4, 5 timed repeats. Raw data: `eval_compare.json`.

| Method | P@1 | R@1 | P@3 | R@3 | P@4 | R@4 | MRR | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|
| Keyword (BM25) | 0.933 | 0.900 | 0.333 | 0.933 | 0.250 | 0.933 | 0.933 | 0.07 | 1.32 |
| Semantic (dense) | 1.000 | 0.967 | 0.356 | 1.000 | 0.267 | 1.000 | 1.000 | 85 | 192 |
| Hybrid (RRF) | 1.000 | 0.967 | 0.356 | 1.000 | 0.267 | 1.000 | 1.000 | 80 | 121 |
| Hybrid + cross-encoder | 1.000 | 0.967 | 0.356 | 1.000 | 0.267 | 1.000 | 1.000 | 1398 | 2055 |

P@3 and P@4 are low by construction: most questions have one relevant chunk. Keyword timing is pure BM25; in the
running application BM25 mode also embeds the query for the gate. Keyword ranking missed t03 ("ill… doctor's note").
**The set is too easy to separate semantic, hybrid and reranking**; the only measured difference is that reranking
costs about 17 times more time here.

## 3. End-to-end answers
Command: `run_eval answers [--mode …] [--rerank] [--ambiguous]`, live model, no model errors in any run.

| Measure | Hybrid (default) | Keyword | Semantic | Hybrid + rerank |
|---|---|---|---|---|
| Answerable passing keyword check | 15/15 | 14/15 | 14/15 | 15/15 |
| False refusals | 0/15 | 1/15 | 0/15 | 0/15 |
| Unanswerable that got an answer | 0/5 | 0/5 | 0/5 | 0/5 |
| Answers citing the expected file | 15/15 | 14/14 | 15/15 | 15/15 |
| Citations to a chunk holding the evidence | 16/16 | 15/15 | 15/15 | 16/16 |
| Answers withheld by the validator | 0 | 0 | 0 | 0 |
| Median seconds per question | 1.6 | 1.4 | 2.4 | 3.6 |

Raw data: `eval_answers_final_hybrid.json`, `eval_answers_method_*.json`. Latency includes the free-tier API and
varies between runs, so compare it loosely.

- "Keyword check" means expected words appear in the answer. It is not a faithfulness judgement. The AI assistant read
  the default run's answers; no independent person has graded them.
- Keyword failure: t03, the passage was never retrieved.
- Semantic failure: t12 (annual leave) answered "24 days" and cited the newer file, but did not state the older value
  of 18. The conflict warning was still shown by the code check.
- Noise: a leave conflict warning appeared on t05, a question about the home office allowance.
- The default was **not** changed because of these test results.

### Ambiguous questions
"What is the allowance?", "How long is it?", "How many days do I get?", "What is the limit?" with no history all
returned "not found". Nothing false was said, but a better system would ask which one the user means.

## 4. Chunk size and embedding model
Command: `run_eval retrieval`. Raw data: `eval_retrieval.json`.

| Chunk size / overlap | Chunks | hit@1 | hit@4 | MRR |
|---|---|---|---|---|
| 300 / 50 | 24 | 0.667 | 1.000 | 0.833 |
| 600 / 100 | 19 | 0.867 | 1.000 | 0.933 |
| 900 / 150 (default) | 17 | 1.000 | 1.000 | 1.000 |
| 1500 / 200 | 17 | 1.000 | 1.000 | 1.000 |

`bge-small-en-v1.5` and `all-MiniLM-L6-v2` both scored 1.0 on hit@1, hit@4 and MRR, so this set does not show that one
is better. These comparisons used the test queries; the defaults were set beforehand and were not changed.

## 5. Manual browser test
Chrome, real UI and API, live model. This was exploratory testing by the AI assistant, not a repeatable suite.

| Case | Expected | Result |
|---|---|---|
| Question before any upload | clear error | pass |
| Upload six sample files | indexed with chunk counts | pass |
| Corrupted, empty, image-only, duplicate, `.md` file | each rejected with a reason | pass |
| Paraphrase, follow-up, conflicting sources | answer with citations | pass |
| Unanswerable and off-topic questions | "not found" | pass |
| Delete a document (one click) | one document removed | pass |
| New conversation | history cleared | pass |
| Prompt-injection file | real fact answered, instruction ignored | pass (one sample) |
| Override: similarity 1.0 | abstain | pass |
| "What is the allowance?" after unrelated questions | not replaced by an old question | **failed, fixed** |
| Upload box size limit | matches the 10 MB server limit | **failed (showed 200 MB), fixed** |
| Delete button | looks like delete | **failed (showed ">"), fixed** |

The first failure: the follow-up rewriter returned an earlier question word for word, so the app answered something
the user had not asked. A code check now rejects that and searches the user's wording (3 regression tests). It does
not stop the rewriter from composing a **new** question that borrows an earlier topic; "Retrieval details" shows what
was searched. In one run a second document was deleted that was not intended; a controlled repeat sent exactly one
delete request per click, so the cause was not established.

Negative API cases (empty, blank and 20,000-character question, unknown field, `top_k` 999, unknown document, file
over 10 MB, wrong type): all returned the expected 4xx status.

A further defect, found while evaluating Project 3 and present here too: the Gemini library raises `httpx2` network
errors, which the code did not catch, so timeouts and dropped connections were not retried. Fixed, with tests in
`tests/test_network_errors.py`; not re-observed against a real network failure.

## 6. Ingestion edge cases and injection
`eval_edge_standin_retrieval.json` (ingestion only): empty, corrupted and image-only PDFs give 422; an identical copy
gives 409. `eval_injection.json`: with the planted file in the context, the model answered the cafeteria hours and did
not follow the instruction. One sample is not a security test.

## How retrieval quality could be improved
1. **Measure on harder data first.** Real, longer documents and questions written by someone else; the current set
   cannot show whether any change helps.
2. **Separate relevant from irrelevant better.** Similarity alone overlaps. Try a cross-encoder score or a small
   verifier as the gate instead of cosine similarity, calibrated the same way.
3. **Paraphrases and vocabulary gaps:** generate two or three rewordings of a question and fuse their results.
4. **Chunking:** keep tables and lists together, add the document title to each chunk, and return the neighbouring
   chunk when a section is split. Re-run the chunk-size comparison on longer documents.
5. **Ambiguous questions:** when several sections score closely, ask which one is meant.
6. **Old and new versions:** store effective dates as metadata and rank the current policy first.
7. **Embeddings:** compare larger models once the test set can tell them apart.

## Not tested
Real or large document collections, tables and multi-column layouts, concurrent users, the OpenAI-compatible
provider against a real service, installation on Linux or macOS, and grading by a person other than the author.
