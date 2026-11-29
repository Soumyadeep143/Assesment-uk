# Reasoning and technical challenges: study assistant

## R1. Why an agentic workflow?
The right next step depends on what the student asks, what is already known and what happened a moment ago: a plan
needs hours, "quiz me on the second topic" needs the plan, and a weak quiz score should lead to revision. A fixed
sequence would run steps nobody asked for. The agency here is deliberately limited: it chooses among defined
actions; it does not invent tools or run open-ended loops.

## R2. Deterministic logic or LLM reasoning?
| Deterministic (Python) | LLM |
|---|---|
| input checks, routing, limits | understanding the request and extracting details |
| missing-information policy and clarification wording | ordering topics, weights, objectives |
| quiz-answer parsing and MCQ scoring | explanations and quiz questions |
| hour allocation, output validation, adaptation rule | grading free-text answers |

Rule: use code when there is one correct procedure; use the model for language and subject knowledge, then validate.

## R3. How is the next action selected?
1. If the message is only answers to the open quiz, evaluate them (no LLM call).
2. Otherwise the LLM returns up to three actions and details as structured output; if it fails, keyword rules are used.
3. A pending clarification keeps the earlier action.
4. `decide` takes the next action; `policy.prepare` fills details from memory or reports what is missing.
5. Conditional edges route to a tool, a question, a fixed reply or the end.
Each step writes its reason to the trace.

## R4. State and conversational context
A LangGraph checkpointer keeps one thread per session with profile, latest plan, current topic, quiz and results,
pending question and a trimmed history. Scratch values are reset each turn. References such as "one of the topics" or
"the second topic" are resolved from the plan. The profile describes the latest plan; a new independent plan does
not copy the old plan's hours, goal or level. State is lost when the server restarts.

## R5. Preventing unnecessary calls and loops
Quiz answers are parsed without the LLM; missing details are asked before any tool runs; greetings and off-topic
messages get fixed replies; identical calls in a turn are skipped; at most 3 steps per message, 2 attempts per tool
and 2 clarification rounds (then an assumption of 10 hours, or the request is dropped); LangGraph's recursion limit
is a backstop.

## R6. Wrong decisions and tool failures
- **Wrong decision:** the trace shows why; the student can rephrase; a message without an actual answer is not graded.
  The system cannot detect on its own that it misread an intent.
- **Failures:** provider errors are retried with backoff; invalid JSON gets one repair round; tool results pass schema
  and tool-specific checks; the tool is tried twice; then a fallback plan or an honest failure message, with memory
  unchanged. A classifier failure falls back to keyword rules, which are much weaker (12/24).

## R7. Agentic compared with sequential
| | Agentic (this project) | Fixed sequence (plan → explain → quiz → grade) |
|---|---|---|
| Fit to requests | runs only what is needed | forces every step |
| Missing information | asks | assumes or fails |
| Adapts to results | yes (revision after weak quiz) | only if hard-coded in order |
| Predictability, testing | harder | easier |
| Cost | one extra classification call per message | no routing call |

For a single fixed course, the sequential design would be simpler and better.

## R8. Evaluating decision quality
- 24 labelled messages compared with the expected action sequence: LLM classifier 24/24, keyword fallback 12/24.
  **The prompt was tuned after seeing earlier runs, so this is not an independent test set.**
- 25 further whole-conversation cases (ambiguous, multi-step, context, off-topic, tool failure, invalid input): 25/25.
  Written by the author of the code and run before the last fixes too, so they are no longer unseen.
- Passing every case means the cases are too easy to show where the agent fails: browser testing still found defects.
- Three multi-step scenarios run live, with the reason for every node.
- Graph tests with a scripted model check routing, limits, memory and recovery.
- Still needed: an untouched set including context-dependent turns, repeated runs, judgement of whether
  clarifications were necessary, and human review of generated content.
