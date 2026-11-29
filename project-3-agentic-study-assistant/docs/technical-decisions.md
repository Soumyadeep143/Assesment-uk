# Technical decision log: study assistant

## 1. An explicit LangGraph state machine
- **Alternatives:** a ReAct-style agent where the model picks tools freely; a plain if/else chain; a fixed pipeline.
- **Why:** routing, retries and limits are visible edges that can be tested, while the next step still depends on the
  request and on results. State and checkpoints come with the library.
- **Trade-off:** less flexible than a free agent; new behaviour needs new code.

## 2. The model interprets, Python decides
- **Alternatives:** let the model choose the next node and invent missing values.
- **Why:** the LLM returns actions and extracted details in a schema. `policy.py` decides whether information is
  sufficient, where a value may come from, and whether to ask. This is testable and explainable.
- **Trade-off:** rules need maintenance and can miss phrasings.

## 3. Deterministic work stays out of the model
- Hour allocation uses weights from the model and arithmetic in Python, so totals always match.
- Multiple-choice answers are scored in Python; quiz answers like `1A 2B 3C` need no LLM call.
- **Alternative:** ask the model for hours and grades. **Rejected** because arithmetic and marking must be consistent.

## 4. Bounded execution and honest failure
- 3 tool steps per message, 2 attempts per tool, 2 clarification rounds, duplicate calls skipped, recursion limit 40.
- Failures keep memory unchanged and say so. A plan can fall back to the student's own topics, labelled as basic.
- A retried quiz asks for at most 3 questions, and the reply says it is shorter.
- **Alternative:** retry until success. Rejected: cost and latency without a bound.

## 5. When may a new plan reuse old details?
- **Earlier behaviour (bug):** every study plan inherited hours, goal and level from the profile.
- **Decision:** once a plan exists, copy details only if the student uses continuation wording ("update", "change",
  "same"…) or names the same subject. A different subject always starts fresh. The classifier is shown only the
  previous subject, so it cannot copy old hours.
- **Alternatives:** always ask again (tedious when editing); let the model judge (not predictable).
- **Trade-off:** wording such as "make it 20 hours" without a continuation word asks again.

## 6. Check the model's study-plan details against the message
- **Problem seen:** the classifier copied a subject and hours from earlier turns, and split "ai/ml" in two.
- **Decision:** for study plans keep only details found in the current message; anything else is asked for or
  inherited by the explicit rules in decision 5.
- **Trade-off:** a correct paraphrase that shares no word with the message is dropped and asked again.

## 7. Explain, in code, what cannot be done
- **Problem seen in browser testing:** a ninth topic that did not exist was explained anyway; 0 hours and 50
  questions were changed without saying so; late quiz answers got "please tell me your answer".
- **Decision:** detect these with simple patterns and reply with the reason, without a model call.
- **Trade-off:** patterns cover common English phrasings only.

## 8. The UI runs each request in a worker thread
- **Problem seen:** Streamlit restarts the script on any interaction, so typing during a slow reply threw the
  reply away although the agent had already changed its memory.
- **Decision:** keep the request as a future in the session and disable input until it finishes.
- **Alternative:** only disable input. Rejected: sidebar widgets would still interrupt the request.

## 9. In-memory checkpointer
`MemorySaver` is enough for a demonstration. Production would use a database checkpointer and authenticated users.
