# Reasoning and technical challenges: RAG

Measurements quoted below come from [the evaluation report](../reports/evaluation-report.md): a small synthetic
set written by the same author as the code.

## R1. Why this chunking strategy?
Policies and FAQs are organised by headings, so a section is the natural unit of meaning. Text is split by heading,
then recursively by paragraph, line, sentence and word, up to 900 characters with 150 overlap. Chunks never cross a
page or section, so citations are precise, and the heading is added to the embedded text so a chunk such as "5 days"
keeps its subject. Overlap protects facts that fall on a boundary. Small chunks lose context; large chunks blur
several topics into one vector. Measured hit@1 was 0.667 at 300 characters, 0.867 at 600 and 1.0 at 900 and 1500.

## R2. Why this embedding model?
`BAAI/bge-small-en-v1.5`: runs on CPU, 384 dimensions, accepts 512 tokens, and expects a short instruction prefix on
queries, which the code adds. Local embedding keeps documents on the machine at that stage. It is configurable
(`EMBEDDING_MODEL`). Against `all-MiniLM-L6-v2` it tied (both 1.0 on hit@1 and MRR), so the set does not
show it is better.

## R3. How is relevance determined?
1. Rank chunks by cosine similarity, BM25, or both fused by reciprocal rank (k = 60); optionally rerank.
2. Keep the top k (4).
3. **Gate:** if no hit has cosine similarity of at least `MIN_SIMILARITY` (0.48), abstain without calling the model.
4. Otherwise keep hits within 0.12 below the threshold, up to 6000 characters.
5. The model may still answer "not answerable", and the output checks may withhold an answer.

**How 0.48 was chosen:** on development and calibration queries only, the lowest similarity of a relevant chunk was
0.501; I subtract 0.02. Relevant and irrelevant scores overlap, so the gate blocks only clear off-topic questions
(3/14 unanswerable in calibration, 2/5 in test) and the model's abstention does the rest. A similarity score is not
a probability of correctness, and its scale depends on the model. BM25 mode is also gated by cosine similarity.

## R4. What causes incorrect retrieval?
Bad extraction (scans, tables, columns); facts split across chunks; paraphrase the ranking cannot bridge; exact codes
that embeddings blur; vague follow-ups; a badly set threshold (false refusals or noise); outdated or duplicate
documents; an index built with another model. One observed case: keyword ranking missed "If I am ill… doctor's note"
because the handbook says "sick leave" and "medical certificate". To debug: read the extracted text, then the ranked
chunks and scores returned in `retrieved[]`, and change one setting at a time against labelled queries.

## R5. How are hallucinations reduced?
Abstain before generation when nothing is relevant; answer only from numbered sources; structured output with an
`answerable` flag; every cited source needs a verbatim quote; invented quotes, unknown source numbers and unsupported
quantities are rejected; one regeneration, then abstain; low temperature (0.1); citations shown to the user.
These **reduce** the risk. They do not verify meaning.

## R6. Comparison with another retrieval method
| | Dense (embeddings) | BM25 (keywords) | Hybrid (used by default) |
|---|---|---|---|
| Paraphrases | usually good | poor | usually good |
| Codes and rare terms | can miss | strong | strong |
| Needs a model | yes | no | yes |
| Score meaning | cosine, model dependent | unbounded | rank only |

The table is expected behaviour. Measured on 15 answerable test queries: keyword MRR 0.933 (0.07 ms), semantic 1.0
(85 ms), hybrid 1.0 (80 ms), hybrid with reranking 1.0 (1398 ms). Keyword missed "If I am ill… doctor's note"
because the handbook says "sick leave" and "medical certificate". Semantic and hybrid could not be told apart.

## R7. Duplicate and conflicting documents
- Identical file (SHA-256) or an existing filename: rejected with 409.
- Identical chunk text in different files (ignoring case and spacing): stored once, all locations listed.
- Near-duplicates with small wording changes are **not** detected.
- Conflicts: sentences from different files with similar wording and different numbers are flagged, and the model is
  asked to report disagreements, to give both values, and to prefer one only if a source states an effective date or
  replacement. Seen live: 18 days (handbook) against 24 days (2026 update).
- Limits: only the retrieved passages are compared; differences in words are missed; the heuristic also fired on two
  questions (t02, t05) where the leave conflict was irrelevant.
