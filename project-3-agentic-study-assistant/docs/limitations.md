# Limitations: study assistant

| Area | Limitation | Possible improvement |
|---|---|---|
| Correctness | explanations, quiz answer keys and free-text grades are not fact-checked; structural checks only | reference material (RAG), second-model review, human spot checks |
| Intent | one known miss: "I need to do better" became a study plan instead of a question | more labelled cases, confidence handling |
| Evaluation | 24 context-free cases, prompt tuned on them; 25 further cases by the same author; one run each | untouched multi-turn set, repeated runs |
| Plan continuation | decided by keywords or the same subject name; "make it 20 hours" asks again; "change" about something else in the message counts as continuation | confirm with the student when unsure |
| Topic references | plan topic names are matched as substrings, so a very short name (e.g. "C") can match inside another word | word-boundary matching |
| Topic references | if the model returns a phrase such as "the second topic" as the topic itself, it may be used literally | always resolve through the plan |
| Adaptation | only one rule: quiz score below 50% adds a revision | spaced repetition, difficulty adjustment |
| Retries | a retried quiz is shortened to at most 3 questions | retry at full size first |
| Fallback | keyword classifier is weak (12/24); fallback plan needs topics named by the student | second model provider |
| Explanations of refusals | impossible hours, missing topics and unreadable answers are detected by English patterns; other phrasings fall through to the model | broader tests, structured validation |
| Multiple requests | at most three actions per message, and repeating the same kind of action ("explain X ... explain Y") runs only once | one slot set per action |
| Model text | occasional stray characters inside generated code are shown as written | output cleaning, review |
| Browser | reloading the page starts a new session; the first load can take 20 s or more on a slow machine | persist the session ID |
| Memory | in process, lost on restart; one plan and one quiz at a time | database checkpointer |
| Security | no authentication; anyone with a session ID can read it; no rate limit | user accounts, quotas |
| Privacy | messages are sent to the model provider | redaction, data agreement |
| Scale | not load tested | queue, async tools |
| Setup | `requirements.txt` not tried in a fresh environment | CI install test |
