# Limitations: RAG

## Not verified
- Quality on real or large document collections. All measurements use 6 small synthetic files (17 chunks).
- Independent grading of answers. Correctness is a keyword check plus reading by the AI assistant that wrote the code.
- Resistance to prompt injection beyond one sample file.
- The OpenAI-compatible provider against a real service.
- Installation on Linux or macOS.
- Concurrency and load.

## Known weaknesses
| Area | Limitation | Possible improvement |
|---|---|---|
| Relevance gate | similarity of relevant and irrelevant chunks overlaps: at 0.48 only 3/14 calibration and 2/5 test unanswerable questions are blocked before the model; BM25 mode is gated by cosine similarity too | verifier model; per-mode rules |
| Ambiguous questions | answered "not found"; no request for clarification | detect several candidate topics and ask |
| Follow-ups | every later question is rewritten by an extra model call, which can attach an earlier topic the user did not mean; only a word-for-word repeat of an old question is rejected | rewrite only when the question needs it; show the rewritten question next to the answer |
| Evaluation set | small and easy; cannot separate semantic, hybrid and reranked ranking; written by the same author as the code | independent questions on real documents |
| Grounding | text matching only; unsupported claims without numbers can pass | entailment or verifier model |
| Citation checks | stricter rules can withhold a correct answer whose quote is paraphrased; number words covered only up to ninety-nine and before common units | claim-level alignment |
| Conflicts | numbers only (plus model report); can flag irrelevant conflicts | restrict to sentences related to the question |
| Duplicates | exact matches only | MinHash or embedding near-duplicate check |
| Documents | no OCR, weak with tables and multi-column layouts | OCR and layout parsing |
| Conversation | history is in memory and lost on restart | persistent store |
| Deletion | the delete button acts at once, without confirmation or undo | confirmation step |
| Persistence | `vectors.npy` and `meta.json` are replaced one after the other; an interruption between them leaves a mismatch, which is refused, not overwritten | single versioned snapshot |
| Index settings | changing chunk size only warns; old chunks keep the old size | re-chunk from stored originals |
| Scale and access | one shared index, linear search, no authentication or rate limit | vector database, auth, tenant filters |
| Language | English models and tokenizer | multilingual models |
