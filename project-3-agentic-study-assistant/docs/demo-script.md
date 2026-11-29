# Demonstration script: study assistant (about 4 minutes)

Model output varies between runs. Rehearse once and narrate what actually happens.

## Setup
In `.env` set `ENABLE_FAULT_INJECTION=true` (turn it off afterwards).
```powershell
cd project-3-agentic-study-assistant
..\.venv\Scripts\Activate.ps1
uvicorn app.api.main:app --port 8001      # terminal 1
streamlit run app/ui/streamlit_app.py     # terminal 2
```
Do not show `.env` on screen.

## Steps
1. **Intro:** the graph in `docs/architecture.md`. Open "Why the agent did this" under each reply.
2. **Clarification:** "I need help preparing." → "It's for my statistics exam." → "About 8 hours."
3. **New plan:** "Make a study plan for Python basics. I'm a beginner with 10 hours." Note it did not copy 8 hours.
4. **Context:** "Quiz me on one of the topics, 3 questions."
5. **Adaptation:** answer so that at least two are wrong (for example all `A`, adjusting to the questions shown).
   Below 50% should add a revision. If you score 50% or more, say why no revision appeared.
6. **Continuation:** "Update my plan to 14 hours."
7. **Recovery:** in the sidebar break `generate_quiz` with `invalid_output`, 1 attempt: "Quiz me on dictionaries,
   5 questions." Show the retry and the shorter-quiz notice.
8. **Failure:** break `explain_topic` with `wrong_shape`, 2 attempts: "Explain recursion." Then ask
   again: a fault applies to one message only and the sidebar resets to "(none)".
9. **Close:** evaluation figures with the tuning caveat, and two limitations.
