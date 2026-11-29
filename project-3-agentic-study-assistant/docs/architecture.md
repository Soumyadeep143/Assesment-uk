# Architecture: Agentic Study Assistant

## Workflow (LangGraph)
```mermaid
flowchart TD
  S([start]) --> VI[validate_input]
  VI -->|rejected| RS[respond]
  VI -->|ok| CI[classify_intent]
  CI --> DE[decide]
  DE -->|duplicate call skipped| DE
  DE -->|details missing| AC[ask_clarification]
  DE -->|no tool needed, or gave up| RD[reply_directly]
  DE -->|ready| EX[execute_tool]
  DE -->|queue empty or step limit| RS
  EX --> VR[validate_result]
  VR -->|error, attempts left| EX
  VR -->|error, none left| RC[recover]
  VR -->|ok| US[update_state]
  US -->|more actions queued| DE
  US -->|done| RS
  AC --> RS
  RD --> RS
  RC --> RS
  RS --> E([end])
```
`GET /graph` returns the diagram generated from the compiled graph.

## Tools
```mermaid
flowchart LR
  EX[execute_tool] --> P[Study planner<br/>LLM: topics, weights<br/>Python: hours]
  EX --> X[Topic explainer<br/>LLM]
  EX --> Q[Quiz generator<br/>LLM, then structural checks]
  EX --> V[Answer evaluator<br/>Python for MCQ<br/>LLM for free text]
  P & X & Q & V --> LC[LLMClient: retries, schema, one repair]
  LC --> PR[Gemini or OpenAI-compatible]
```

## State
```mermaid
flowchart LR
  subgraph kept[Kept per session: MemorySaver thread]
    A[profile] --- B[plan] --- C[current_topic] --- D[quiz and results] --- F[pending question] --- G[history, trimmed]
  end
  subgraph turn[Reset every turn]
    H[message] --- I[action queue] --- J[slots] --- K[attempts, steps, done] --- L[result, error] --- M[trace]
  end
```

## Components
| Path | Responsibility |
|---|---|
| `app/agents/classifier.py` | quiz-answer parser, LLM intent classifier, keyword fallback, topic references |
| `app/agents/policy.py` | fill missing details from memory, or decide to ask |
| `app/graph/` | nodes, routing, reply rendering |
| `app/tools/` | the four tools |
| `app/services/` | LLM layer, sessions and locks, fault injection |
| `app/api`, `app/ui` | FastAPI and Streamlit |
