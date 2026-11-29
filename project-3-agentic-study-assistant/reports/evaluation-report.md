# Evaluation report: study assistant

Run date: 2026-11-29 · model: `gemini-3.5-flash-lite` · Python 3.11, Windows 11

## Action selection
24 labelled messages in `app/evaluation/decision_cases.json`; a case passes if the whole action sequence matches.

| Classifier | Result | Raw data |
|---|---|---|
| LLM | 24/24 | `decisions_llm.json` |
| Keyword fallback | 12/24 | `decisions_rules.json` |

A further 25 cases (`app/evaluation/unseen_cases.json`) passed 25/25 (`unseen_eval.json`). These figures are from the
code after the browser-testing fixes. **The 25 cases are no longer unseen:** they had already been run once
(`unseen_eval_before_browser_fixes.json`, also 25/25) before those changes. The author of the code wrote them.

**This is not an independent evaluation.** The classifier prompt was changed after earlier runs on the same 24 cases
(`decisions_llm_run1_before_fixes.json`, `decisions_llm_run2_before_grounding_fix.json`). The cases are sent without
conversation context, so follow-ups and answers to pending questions are not covered by that figure.

## Multi-step scenarios (live)
Transcripts with the reason for every node: [`scenarios_live.md`](scenarios_live.md). Failures in scenario 3 are
injected on purpose.

| Scenario | Observed in the latest run |
|---|---|
| 1 Multi-step learning | plan with 4 topics → quiz on the first plan topic → answers `1A 2B 3C` graded 3/3. Score was above 50%, so no revision |
| 2 Ambiguous request | asked for subject and hours, then only hours, then made an 8-hour statistics plan |
| 3 Failure and recovery | invalid output → retry → shorter quiz (disclosed); planner outage → basic fallback plan; wrong shape twice → honest failure, memory kept; next attempt succeeded |

The adaptive revision step was observed live in the preceding run, where the same answers scored 0/3:
`scenarios_live_run2_before_plan_fix.md`. Quiz content differs between runs, so the score does too.

Earlier runs are kept: the first showed a one-topic plan for "Python basics", an unhelpful reply to an ambiguous
request, and a quiz shortened without notice. These were fixed.

## Study-plan state fix (live check)
`bug4_live_check.txt`: Python 40 h → "plan for world history" asked for hours → 6 h → "update my plan to 9 hours"
kept world history.

## Tests
`pytest`: 105 passed (scripted model): tools, routing, clarification, memory, limits, retries, fallback, API.

## Browser testing (current code except where noted)
Run by the AI assistant in Chrome and through the API; not an independent user test. Problems found and fixed: quiz
layout broken (especially with code), a reply lost when typing while the agent worked, "Make a study plan" not
understood, a non-existent topic explained anyway, silent handling of impossible hours and of more than 10 questions,
unclear replies to late or invalid quiz answers, a claim not checked, and a fallback plan not stored in the profile.
Regression tests: `tests/test_browser_findings.py`. The last fix (fallback plan profile) was tested by unit test only.
The scenario transcripts and live figures above were re-run after these fixes.

## Defect found while evaluating: network errors were not retried
A dropped connection to Gemini crashed an evaluation run. The Gemini library sends requests with `httpx2`, and the
code caught only `httpx` errors, so timeouts and dropped connections skipped the retry and failure handling. Earlier
tests simulated provider failures and could not see this. Fixed in `app/services/llm.py`;
`tests/test_network_errors.py` raises both kinds of error. The fix was not re-observed against a real network failure.

## What the results indicate
Routing works on the cases tried and failures are handled without losing memory. They do **not** show
production-level reliability: the sample is small and self-written, the prompt was tuned on it, each case ran once,
and the factual quality of explanations, answer keys and grades was not assessed.

## Next steps
An untouched multi-turn test set written by someone else; repeated runs to measure variation; human review of
generated quizzes and explanations; latency percentiles and token cost.
