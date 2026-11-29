# Demonstration script: RAG (about 4 minutes)

Check `python download_models.py --check` shows three `OK` lines first. Rehearse once and describe what actually
happens; model wording varies between runs.

## Setup
```powershell
cd project-1-rag
..\.venv\Scripts\Activate.ps1
uvicorn app.api.main:app --port 8000      # terminal 1
streamlit run app/ui/streamlit_app.py     # terminal 2
```
Start with an empty index: if `data/index` exists from testing, move it elsewhere first.

## Steps
1. **Intro (20 s):** problem, pipeline diagram (`docs/architecture.md`).
2. **Upload** all six files in `data/sample_docs`. Point out chunk counts.
3. **Factual:** "How long is the probation period?" Open the citation and show the snippet.
4. **Paraphrase:** "My laptop was stolen. How quickly must I tell someone?"
5. **Follow-up:** "What is the warranty on the R200?" then "And how long is the battery covered?" Show
   "Searched for" under Retrieval details.
6. **Conflict:** "How many days of paid annual leave do full-time employees get?"
7. **Unanswerable:** "What is the capital city of Australia?" and "How many days of bereavement leave are provided?"
8. **Edge cases:** upload `data/edge_cases/corrupted.pdf` and `remote_work_policy_copy.txt`; show the errors.
9. **Close (30 s):** show the evaluation report, say what is measured, and name two limitations.

If an answer is wrong during rehearsal, keep it: open Retrieval details and explain which stage failed.
