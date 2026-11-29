# Document Question Answering with RAG (Problem Statement 1)

Upload PDF and TXT files and ask questions. Answers are generated only from retrieved passages, carry citations,
and the system says so when the documents do not contain the answer.

> **Verification status.** Tested on Windows 11 with the real embedding model and a live Gemini model on a small
> synthetic document set: see the [evaluation report](reports/evaluation-report.md). It has not been tried on real
> document collections or under load.

## Features
- Multiple PDF/TXT uploads with validation; PyMuPDF extraction; cleaning; section-aware chunking
- Sentence Transformers embeddings, exact FAISS search, persisted to disk
- Dense, BM25 or hybrid (reciprocal rank fusion) ranking; optional cross-encoder reranking; metadata filter by document
- Relevance gate and abstention; verbatim-quote, citation and number checks on every answer
- Follow-up question rewriting; duplicate detection; conflict reporting

## Technology
Python 3.11 · FastAPI · Sentence Transformers · FAISS · PyMuPDF · LangChain text splitters · Gemini (or any
OpenAI-compatible API) · Pydantic · Streamlit · Pytest

## Install
From `project-1-rag/` (Windows PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip   # required: the pip bundled with Python 3.11.3 was too old to resolve these
pip install -r requirements.txt
copy .env.example .env            # then put your GEMINI_API_KEY in .env
python download_models.py         # once; see "Embedding models" below
python data/make_samples.py       # optional: rebuild the sample documents
```
On Windows this installs the CPU build of PyTorch. On Linux the default wheel includes CUDA and is much larger;
to avoid that, run `pip install torch --index-url https://download.pytorch.org/whl/cpu` after upgrading pip and
before the requirements (not tried here).

## Embedding models
The application loads models from the local Hugging Face cache only; it never downloads while running. About
300 MB in total, cached under `%USERPROFILE%\.cache\huggingface\hub` (change with `HF_HOME`).

1. Connect to a network that can reach Hugging Face's file servers.
2. `python download_models.py` (resumes partial downloads, then loads each model).
3. `python download_models.py --check` (offline). Expect `OK` three times: 384, 384, and the reranker.
4. `python -m pytest -q -m integration`, then the evaluation commands below.

If the model is missing, the API starts but `/health` reports `unavailable` with the fix, and other routes return 503.

**Changing the model later:** a saved index is tied to the model that built it. The API refuses to use it and leaves it
untouched. `python reindex.py` shows what would change; `python reindex.py --yes` backs up the old files and
re-embeds. Stop the API first.

## Configuration (`.env`)
See `.env.example`. Main settings: `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY`, `EMBEDDING_MODEL`, `CHUNK_SIZE`,
`CHUNK_OVERLAP`, `RETRIEVAL_MODE`, `TOP_K`, `MIN_SIMILARITY` (0.48, calibrated for the default model; recalibrate
if you change it), `RERANK_ENABLED`, `MAX_FILE_MB` (also update `.streamlit/config.toml`).
Without a key, upload and retrieval work and `/query` returns HTTP 503 with the retrieved passages.
Retrieved document text is sent to the configured model provider.

## Run
```powershell
uvicorn app.api.main:app --port 8000      # API and Swagger: http://127.0.0.1:8000/docs
streamlit run app/ui/streamlit_app.py     # second terminal
```
The server's settings apply. The UI overrides them only when "Override server settings" is ticked.

## API
| Method and path | Purpose |
|---|---|
| `POST /documents` | upload files (multipart field `files`) |
| `GET /documents` · `DELETE /documents/{doc_id}` | list, delete |
| `POST /query` | ask a question |
| `DELETE /sessions/{session_id}` | forget conversation history |
| `GET /health` | status, including why the service is unavailable |
| `GET /config` | default retrieval settings |

Status codes: 201 uploaded, 207 some files failed, 404 unknown document, 409 duplicate or empty index,
413 too large, 415 unsupported type, 422 unreadable or invalid, 503 language model, embedding model or index
unavailable.

### Example
```bash
curl -F "files=@data/sample_docs/r200_product_faq.txt" http://127.0.0.1:8000/documents
curl -H "Content-Type: application/json" -d '{"question":"What does error E14 mean?","session_id":"demo"}' http://127.0.0.1:8000/query
```
Response fields: `status` (`answered`, `not_found`, `llm_unavailable`), `answer`, `citations[]` (file, page,
section, snippet), `conflicts[]`, `abstention_reason`, `standalone_question`, `retrieved[]`, `warnings[]`.
Answer text from a live run: *"Error E14 indicates that the lidar sensor is obstructed [1]. To resolve this, wipe
the sensor window and restart [1]."*

## Test and evaluate
```powershell
python -m pytest -q -m "not integration"    # no model or key needed
python -m pytest -q -m integration          # real embedding model
python -m app.evaluation.run_eval calibrate # choose MIN_SIMILARITY (never uses the test queries)
python -m app.evaluation.run_eval compare   # keyword, semantic, hybrid, reranked
python -m app.evaluation.run_eval retrieval # embedding models and chunk sizes
python -m app.evaluation.run_eval edge
python -m app.evaluation.run_eval answers   # live, uses your key
```

## Layout
```
app/api/        routes            app/services/  extraction, chunking, embeddings, FAISS, retrieval,
app/models/     schemas                          generation, grounding checks, LLM provider
app/ui/         Streamlit         app/evaluation/
data/           sample documents, edge cases, labelled queries      reports/  results     tests/
```

## Known limitations
No OCR; no authentication; one shared index for all users; conversation history is in memory. Grounding checks do
not prove an answer is true. Conflict detection covers differing numbers (plus whatever the model reports) and can
flag a conflict unrelated to the question. Ambiguous questions get "not found", not a clarifying question.
Full list: [`docs/limitations.md`](docs/limitations.md).

## Documentation
[Architecture](docs/architecture.md) · [Decisions](docs/technical-decisions.md) · [Reasoning answers](docs/reasoning-answers.md) · [Evaluation](reports/evaluation-report.md) · [Limitations](docs/limitations.md) · [Demo script](docs/demo-script.md) · [Sample questions](docs/sample-questions.md)

## AI tool disclosure
Claude (Anthropic) was used as an AI coding assistant: it designed the architecture and wrote the code, tests,
synthetic sample data, evaluation scripts and documentation, and ran the tests reported here.
See [`../ai-tools-disclosure.md`](../ai-tools-disclosure.md).
