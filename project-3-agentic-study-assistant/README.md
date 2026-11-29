# Agentic AI Study Assistant (Problem Statement 3)

A study assistant built as a LangGraph state machine. It works out what a student is asking for, asks for missing
details, picks one of four tools, validates the result, remembers it, and adapts: a weak quiz score triggers a
short revision of the topic.

## Features
- Study plans, topic explanations, quizzes, and answer evaluation (four separate tools)
- Dynamic routing with conditional edges; several actions in one message ("explain X then quiz me")
- Clarifying questions, limited to two rounds
- Says why when it cannot do something: impossible study hours, a topic that is not in the plan, more than
  10 questions, or answers that match no open question
- Study-plan details are taken only from what the student typed, not copied by the model from earlier turns
- References resolved from memory ("quiz me on the second topic")
- Hours allocated, multiple-choice scored and limits enforced by Python, not by the model
- Bounded retries, one JSON repair round, fallback plan, keyword fallback if the classifier is down
- Per-turn execution trace that states why each action was chosen
- Optional fault injection for demonstrating recovery

## Technology
Python 3.11 · FastAPI · LangGraph · Pydantic · Gemini (or any OpenAI-compatible API) · Streamlit · Pytest

## Install
From `project-3-agentic-study-assistant/` (Windows PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # then put your GEMINI_API_KEY in .env
```

## Configuration (`.env`)
| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini` or `openai_compatible` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | model name |
| `GEMINI_API_KEY` | – | required for Gemini |
| `LLM_BASE_URL`, `LLM_API_KEY` | – | for `openai_compatible` |
| `LLM_TIMEOUT`, `LLM_MAX_RETRIES` | 30, 2 | per request |
| `MAX_STEPS_PER_TURN` | 3 | tool steps per message |
| `MAX_TOOL_ATTEMPTS` | 2 | attempts per tool step |
| `MAX_CLARIFICATION_ROUNDS` | 2 | questions before giving up or assuming |
| `ENABLE_FAULT_INJECTION` | false | allow `simulate_failure` in requests |

Without a key the service still starts; tool requests return HTTP 503 and say what to configure.
Student messages are sent to the configured model provider.

## Run
```powershell
uvicorn app.api.main:app --port 8001      # API and Swagger: http://127.0.0.1:8001/docs
streamlit run app/ui/streamlit_app.py     # second terminal
```

## API
| Method and path | Purpose |
|---|---|
| `POST /chat` | one conversation turn |
| `GET /sessions/{id}` | inspect memory (quiz answers hidden) |
| `DELETE /sessions/{id}` | forget a session |
| `GET /health` | status and configuration |
| `GET /graph` | Mermaid diagram generated from the compiled graph |

Status codes: 200 (includes `needs_clarification` and `recovered`), 403 fault injection disabled,
404 unknown session, 422 invalid input, 502 tool failed, 503 model not configured.

### Example
```http
POST /chat
{"session_id": "demo", "message": "I need help preparing."}
```
Response (trace shortened):
```json
{"session_id": "demo", "status": "needs_clarification",
 "reply": "To build your study plan, please tell me which subject or skill you want to study and how many hours you have in total.",
 "outputs": [],
 "trace": [{"node": "decide", "decision": "clarify", "reason": "'study_plan' is missing: subject, available_hours"}]}
```
Full live transcripts: [`reports/scenarios_live.md`](reports/scenarios_live.md).

Demonstrating failure recovery (needs `ENABLE_FAULT_INJECTION=true`):
```json
{"message": "quiz me on loops", "simulate_failure": {"target": "generate_quiz", "mode": "invalid_output", "times": 1}}
```

## Test and evaluate
```powershell
python -m pytest -q                                             # simulated model, no key needed
python -m app.evaluation.run_eval decisions --classifier rules  # keyword fallback
python -m app.evaluation.run_eval decisions --classifier llm    # live, uses your key
python -m app.evaluation.run_eval scenarios                     # live, the three scenarios
```

## Layout
```
app/agents/     intent classifier, quiz-answer parser, decision policy
app/graph/      LangGraph wiring, nodes, reply rendering
app/tools/      planner, explainer, quiz, evaluator
app/state/      typed state and shared schemas
app/services/   LLM provider layer, sessions, fault injection
app/api/        FastAPI routes        app/ui/  Streamlit
tests/          unit, graph and API tests      reports/  live results
```

## Known limitations
Memory is in-process and lost on restart; there is no authentication; model-written explanations and quiz answer
keys are not fact-checked. A new study plan does not copy hours, goal or level from the previous one unless
you say you are changing it ("update", "adjust", "same"…) or name the same subject.
Full list: [`docs/limitations.md`](docs/limitations.md).

## Documentation
[Architecture](docs/architecture.md) · [Decisions](docs/technical-decisions.md) · [Reasoning answers](docs/reasoning-answers.md) · [Evaluation](reports/evaluation-report.md) · [Scenario transcripts](reports/scenarios_live.md) · [Limitations](docs/limitations.md) · [Demo script](docs/demo-script.md)

## AI tool disclosure
Claude (Anthropic) was used as an AI coding assistant: it designed the architecture and wrote the code, tests,
evaluation scripts and documentation, and ran the tests and live evaluations in `reports/`.
See [`../ai-tools-disclosure.md`](../ai-tools-disclosure.md).
