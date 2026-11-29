# Technical decision log: RAG

Reasons below are design reasoning unless a measurement is cited.

## 1. Section-aware recursive chunking (900 characters, 150 overlap)
- **Decision:** split at headings first, then paragraph, line, sentence and word. Never cross a page or section.
- **Alternatives:** fixed-size windows; one chunk per page; embedding-based semantic chunking.
- **Why:** keeps a rule and its context together and makes every citation point to one page and heading. Semantic
  chunking adds cost and another thing to tune before there is evidence it is needed.
- **Trade-off:** heading detection is a regular expression and can misread unusual layouts. Measured
  hit@1 on the 15 answerable test queries: 0.667 at 300 characters, 0.867 at 600, 1.0 at 900 and 1500. The default
  was set before this run. With documents this short it says little about larger ones.

## 2. `BAAI/bge-small-en-v1.5` embeddings
- **Alternatives:** `all-MiniLM-L6-v2` (smaller); larger BGE or E5 models; a hosted embedding API.
- **Why:** small enough for a CPU, 384 dimensions, 512-token input (900 characters fits comfortably), runs
  locally so documents are not sent anywhere for embedding.
- **Trade-off:** English only. The choice rests on published characteristics: on this project's queries it and
  MiniLM both scored 1.0, so the comparison does not separate them.

## 3. FAISS `IndexFlatIP`, exact search
- **Alternatives:** FAISS IVF or HNSW; Chroma, Qdrant, pgvector.
- **Why:** exact results, no index tuning, no server. With normalised vectors the inner product is cosine similarity.
- **Trade-off:** search time grows linearly and the index is rebuilt after changes. For large or multi-user data,
  move to a database with metadata filtering and incremental updates.

## 4. Hybrid ranking with reciprocal rank fusion
- **Alternatives:** dense only; BM25 only; weighted sum of scores.
- **Why:** BM25 catches exact terms such as `E14`; embeddings are meant to catch paraphrases. RRF combines ranks, so
  the two score scales need no calibration.
- **Evidence:** keyword ranking missed one paraphrased question (t03, "ill… doctor's note"); semantic and hybrid
  found it (MRR 0.933 against 1.0). Semantic and hybrid tied, so hybrid is kept for exact terms on design grounds.
- **Reranking is off by default:** no measured gain, median retrieval time 1398 ms against 80 ms.

## 5. Answer checks in code, with abstention
- **Alternatives:** trust the prompt; a second LLM as verifier; an NLI entailment model.
- **Why:** cheap, repeatable and testable. Every cited source needs a quote found verbatim in it, no quote may be
  invented, and stated quantities must appear in the cited text.
- **Trade-off:** this is text matching, not proof. A false claim without numbers next to a real quote passes (there
  is a test that records this).

## 6. Never replace a saved index silently
- **Alternatives:** start empty on mismatch (the earlier behaviour, which let the next upload overwrite the old
  index); rebuild automatically.
- **Why:** an index belongs to the model that built it. The API now starts in an "unavailable" state, explains why,
  and `python reindex.py` is a dry run until `--yes`, which backs up first.

## 7. The server owns retrieval settings
The UI sends none by default. An explicit "Override server settings" box starts from the values of `GET /config`.

## 8. Relevance threshold 0.48 from a pre-stated rule
- **Decision:** lowest similarity reached by a relevant chunk on development and calibration queries, minus 0.02.
- **Alternatives:** keep the guessed 0.60; maximise balanced accuracy (0.59).
- **Why:** 0.59 would have refused 4 of 25 answerable calibration questions. A wrong refusal here cannot be recovered,
  while an unanswerable question that passes can still be declined by the model.
- **Trade-off:** the gate blocks few unanswerable questions (3/14 in calibration). More model calls, more reliance on
  the model's abstention.

## 9. Reject a follow-up rewrite that only repeats an old question
Found in a browser test: "What is the allowance?" was replaced by an earlier question about annual leave. The check is
deliberately narrow (same words as an earlier question, and the new words dropped) so that normal follow-ups are not
affected.
