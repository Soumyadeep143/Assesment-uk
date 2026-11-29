# Mandatory challenge: think like a GenAI engineer

## Approach
Treat the model as an unreliable component. Measure each stage separately, check its output in code, and make
"I don't know" a normal, designed result. Before changing anything, I would log per request: trace ID, input, rewritten
query, retrieved chunk IDs and scores, model and prompt versions, parameters, raw output, validation result,
latency, tokens and errors. Redact personal data and limit access and retention.

## 1, 2 and 5. Root causes, investigation, and which technique fixes what

| Symptom | Likely causes | How to investigate | Fix (category) |
|---|---|---|---|
| Confident wrong answers | Missing or wrong evidence; model uses prior knowledge; stale or conflicting sources; misreading | Re-run with the correct passage supplied by hand. Now right → retrieval. Still wrong → prompt or model. Source wrong → data | Retrieval first; grounding checks (application logic); stricter prompt; model only after those |
| Irrelevant retrieval | Bad parsing or chunking; vocabulary mismatch; vague follow-up; no relevance cut-off; stale index | Read the parsed text and top-k; measure Recall@k and MRR on labelled queries; change one variable at a time | Retrieval: parsing, chunking, hybrid search, query rewriting, reranker, metadata filters |
| Unexpected output format | Free-text prompting; truncation; schema drift; weak model | Group parse errors; check finish reason and token limits | Application logic: structured output mode, schema validation, one bounded repair, safe failure. Prompting helps but guarantees nothing |
| API failures and slowness | Rate limits, outages, oversized prompts, missing timeouts, retry storms | Per-stage latency percentiles; error codes; correlate with prompt size and load | Application logic: timeouts, backoff with jitter, retry budget, circuit breaker, fallback, queue |
| Different results for the same query | Sampling; provider nondeterminism; silent model updates; changed index or history; unstable ties | Replay with frozen context. Context differs → retrieval or state. Same context, different output → generation | Low temperature, pinned model and prompt versions, stable ordering, caching. Reduces variation; may not remove it |

## 3. Proposed pipeline
Diagram and stage notes: [`architecture.md`](architecture.md). It is a **target design**; the table at the end says
which parts exist in the two projects.

## 4. Validating accuracy and reliability
- **Golden set:** real and adversarial queries labelled with correct sources and answers, including unanswerable,
  ambiguous, conflicting and injection cases. Keep tuning and held-out sets apart.
- **Retrieval:** Recall@k, MRR, precision of what actually reaches the model.
- **Generation:** correctness, claim-level support, citation accuracy.
- **Abstention:** false answers on unanswerable queries **and** false refusals on answerable ones. Either number
  alone can be gamed.
- **Format and stability:** first-try schema validity; repeat queries and compare facts, not wording.
- **Operations:** p50/p95/p99 latency, timeout and fallback rates, cost per successful answer.
- **LLM judges:** useful for scale only after being compared with human labels.
- **Release:** run the set on every model, prompt or index change; set pass limits by risk; canary and roll back.
- **Fault injection:** 429, 500, timeouts, malformed JSON, empty index.

## 6. When it cannot answer confidently
Do not use the model's self-reported confidence unless it has been calibrated. Use evidence signals and checks,
and say which case applies:
- **No evidence:** "not found in the available sources", plus what would help.
- **Ambiguous question:** one specific clarifying question.
- **Conflicting sources:** show each value with its source and date; do not silently pick one.
- **Partial evidence:** answer the supported part and name the gap.
- **Dependency failure:** say the service failed. Never report it as "no answer exists".
- **High impact:** route to a person.

## 7. Trade-offs

| Technique | Reliability gain | Latency | Cost | Complexity |
|---|---|---|---|---|
| Schema validation, rule checks | Catches format and rule errors | very small | very small | low |
| Hybrid search | Helps exact terms and paraphrases; measure it | small | low | medium |
| Reranker | Often better precision | moderate | moderate | medium |
| Larger model | May reason better | often higher | higher | easy to swap, must re-evaluate |
| LLM verifier | Catches some unsupported claims; can be wrong | extra call | extra call | medium |
| Retries and fallback | Better availability | worse tail latency | more | medium |
| Caching | Consistent repeats; can go stale | much lower on hits | lower | invalidation and access scoping |

**Order of work:** (1) tracing and a golden set; (2) timeouts, schema validation and abstention; (3) fix the
largest *measured* error source, checking retrieval before changing models; (4) add rerankers, verifiers or
bigger models only when their measured gain pays for their cost. Low-risk chat can favour speed; financial,
medical or other high-impact use should accept more latency and review.

## Justification of the main choices
- **Measure first:** the same symptom (a wrong answer) can come from data, retrieval or generation, and each needs a
  different fix. Changing the model first hides the cause and costs the most.
- **Checks in code before more model calls:** schema, citation and rule checks are cheap, repeatable and testable.
- **Abstain rather than guess:** a visible "not found" can be acted on; a confident wrong answer cannot.
- **Bounded retries:** unlimited retries turn an outage into cost and latency.
- **Hybrid retrieval and reranking only if measured:** both add moving parts that must earn their place.

## Where the two projects stand
**P1** = document Q&A, **P3** = study assistant.

| Measure | Status | Where and evidence |
|---|---|---|
| Input validation | implemented, tested | P1, P3 |
| Provider timeout, bounded retry with backoff | implemented, tested with simulated failures | P1, P3 |
| Schema validation with one repair round | implemented, tested; used live | P1, P3 |
| Follow-up query rewriting | implemented, exercised live on 2 cases | P1 |
| Abstention when the model finds no answer | implemented, exercised live; 0/5 unanswerable test questions answered | P1 |
| Citation, quote and number checks | implemented, tested; text matching only | P1 |
| Conflict reporting | implemented, seen live; numbers only | P1 |
| Execution limits, failure fallback, fault injection | implemented, tested and run live | P3 |
| Deterministic scoring and allocation | implemented, tested | P3 |
| Labelled evaluation cases | implemented, small and self-written | P1, P3 |
| Hybrid retrieval with embeddings | implemented, measured on a small synthetic set (tied with semantic only) | P1 |
| Similarity relevance gate | implemented, calibrated (0.48); **weak**: blocked 3/14 unanswerable calibration questions | P1 |
| Cross-encoder reranker | implemented, measured; no gain on this set, off by default | P1 |
| OpenAI-compatible provider | **implemented, not verified against a live service** | P1, P3 |
| Prompt-injection resistance | mitigations implemented; one live sample each, **not** a security evaluation | P1, P3 |
| Trace IDs, per-request deadline, persistent traces | proposed only | |
| Permission-filtered retrieval, authentication | proposed only (P1 can only filter by chosen documents) | |
| Circuit breaker, fallback model, response cache | proposed only | |
| Claim-level verification, human review queue | proposed only | |
| Canary release and rollback | proposed only | |
