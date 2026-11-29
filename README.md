# Generative AI Assessment

Two independent applications and the mandatory reasoning challenge.

| Folder | Contents |
|---|---|
| [`project-1-rag/`](project-1-rag/README.md) | **Problem Statement 1:** question answering over PDF and TXT files, with citations; says so when the documents do not contain the answer |
| [`project-3-agentic-study-assistant/`](project-3-agentic-study-assistant/README.md) | **Problem Statement 3:** LangGraph study assistant that plans, explains, quizzes, evaluates answers and recovers from tool failures |
| [`mandatory-reasoning-challenge/`](mandatory-reasoning-challenge/reasoning-challenge.md) | Written reasoning challenge and its [architecture diagram](mandatory-reasoning-challenge/architecture.md) |

All architecture diagrams as images: [`diagrams/`](diagrams/README.md).

## Requirements
- Python 3.11
- A Gemini API key, or any OpenAI-compatible API (see each project's `.env.example`)
- For Project 1, about 300 MB of embedding models, downloaded once

Tested on Windows 11. Commands below are for Windows PowerShell.

## Quick start
Each project has its own dependencies and `.env` file. Run these from the project's folder.

### Project 1: document question answering
```powershell
cd project-1-rag
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env            # then add your GEMINI_API_KEY
python download_models.py         # once
uvicorn app.api.main:app --port 8000
```

### Project 3: study assistant
```powershell
cd project-3-agentic-study-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env            # then add your GEMINI_API_KEY
uvicorn app.api.main:app --port 8001
```

### User interface
With the API running, open a second terminal in the same project folder:
```powershell
.venv\Scripts\Activate.ps1
streamlit run app/ui/streamlit_app.py
```

API documentation (Swagger) is at `http://127.0.0.1:8000/docs` for Project 1 and `http://127.0.0.1:8001/docs` for
Project 3.

## Tests
Run from the project's folder:

| Project | Command | Needs |
|---|---|---|
| 1 | `python -m pytest -q -m "not integration"` | no model or key |
| 1 | `python -m pytest -q -m integration` | downloaded embedding model |
| 3 | `python -m pytest -q` | no key (simulated model) |

## Documentation
| | Project 1 | Project 3 |
|---|---|---|
| Architecture | [link](project-1-rag/docs/architecture.md) | [link](project-3-agentic-study-assistant/docs/architecture.md) |
| Technical decisions | [link](project-1-rag/docs/technical-decisions.md) | [link](project-3-agentic-study-assistant/docs/technical-decisions.md) |
| Reasoning answers | [link](project-1-rag/docs/reasoning-answers.md) | [link](project-3-agentic-study-assistant/docs/reasoning-answers.md) |
| Evaluation | [link](project-1-rag/reports/evaluation-report.md) | [link](project-3-agentic-study-assistant/reports/evaluation-report.md) |
| Limitations | [link](project-1-rag/docs/limitations.md) | [link](project-3-agentic-study-assistant/docs/limitations.md) |
| Demo script | [link](project-1-rag/docs/demo-script.md) | [link](project-3-agentic-study-assistant/docs/demo-script.md) |

## Data and privacy
Both applications send text to the configured model provider: Project 1 sends retrieved document passages, and
Project 3 sends student messages. Neither has authentication.

## Building the submission ZIP
```powershell
python build_submission.py
```
Writes `assessment-submission.zip` next to this folder, leaving out virtual environments, caches, logs and `.env`
files. It stops if it finds what looks like an API key.

## AI tool disclosure
AI coding assistants were used. See [`ai-tools-disclosure.md`](ai-tools-disclosure.md).
