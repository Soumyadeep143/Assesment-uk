# Final checklist

As of 2026-11-29. PASS is used only where there is evidence. **Overall: not ready to submit** (demonstration and AI
disclosure are incomplete).

## Status
| Deliverable | Status | Evidence | Remaining work |
|---|---|---|---|
| RAG implementation | PASS | 99 tests including the real embedding model; browser test; live upload and query in a fresh environment | none required |
| RAG retrieval threshold | PASS | `eval_calibrate.json`; 0.48 by a pre-stated rule | gate is weak against unanswerable questions (documented) |
| RAG method comparison | PASS | `eval_compare.json`, `eval_answers_method_*.json` | set too easy to separate semantic, hybrid and reranked |
| RAG evaluation | PASS | 20 test and 4 ambiguous questions run live | small synthetic set, same author; no independent grading |
| Agent implementation | PASS | 105 tests; live scenarios; browser tests | none required |
| Agent evaluation | PARTIAL | 24/24 labelled, 25/25 further cases, 3 scenarios | prompt tuned on the 24; the 25 are no longer unseen; content quality not reviewed |
| Documentation (both) | PASS | READMEs, architecture, decisions, reasoning answers, evaluation, limitations | candidate review |
| Mandatory challenge | PASS | `mandatory-reasoning-challenge/`, all 7 items, diagram | candidate review |
| Fresh-environment install, RAG | PASS | install, 93 tests, both servers, live query (before the network-error fix) | not tried on another computer or Linux |
| Fresh-environment install, agent | PARTIAL | dependencies installed | tests and servers not run there |
| Mermaid diagrams render | NOT TESTED | written, never rendered | preview in GitHub or a Mermaid viewer |
| AI disclosure | PARTIAL | `ai-tools-disclosure.md` | **candidate fills the `[CONFIRM]` fields** |
| Demonstration video | PARTIAL | RAG video made (results card shows the old test count); agent footage recorded | finish rendering; **candidate records the voiceover** |

## Requirement map
### Problem 1
| Requirement | State |
|---|---|
| F1-F10 | tested and run live; F10 (no unsupported answers) is reduced by checks, **not guaranteed** |
| 10+ queries, 3+ edge cases, behaviour when unanswerable, how to improve retrieval | in the evaluation report |
| Reasoning R1-R7, 3+ decisions, diagram, sample documents and queries | written |

### Problem 3
| Requirement | State |
|---|---|
| F1-F11: intent, tools, state, routing, clarification, failures, limits | tested and run live (failures injected) |
| 3+ multi-step scenarios with reasons | `reports/scenarios_live.md` |
| Reasoning R1-R8, 3+ decisions, diagram, evaluation, limitations | written |

## Before submitting (candidate)
- [ ] Read every document and the code well enough to explain it
- [ ] Complete `ai-tools-disclosure.md`
- [ ] Preview the diagrams
- [ ] Add your voiceover to the videos; set `ENABLE_FAULT_INJECTION=false` in the agent `.env`
- [ ] `python build_submission.py`; open the ZIP and check it
- [ ] Submit this folder and the videos, not the older `genai-assessment`
