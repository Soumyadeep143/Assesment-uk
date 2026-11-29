# Proposed reliable pipeline

Target design for the mandatory challenge. It is not a description of either project; see the status table in
[`reasoning-challenge.md`](reasoning-challenge.md).

## Pipeline
```mermaid
flowchart TD
  I[Request] --> IV[Validate input · set deadline · assign trace ID]
  IV --> C{Cache hit for same user scope,<br/>query, index and prompt version?}
  C -->|yes| OUT[Response]
  C -->|no| RW[Rewrite query using conversation] --> RT[Permission-filtered hybrid retrieval] --> RR[Rerank]
  RR --> G{Enough evidence?}
  G -->|no| AB[Abstain or ask one clarifying question]
  G -->|yes| LLM[Generate structured answer<br/>timeout · bounded retry · circuit breaker]
  LLM -->|unavailable| FB[Approved fallback model,<br/>or sources only, labelled]
  FB -->|generated text| V1
  LLM --> V1{Schema valid?}
  V1 -->|no, once| LLM
  V1 -->|still no| AB
  V1 -->|yes| V2{Citations exist and support claims?<br/>Business rules pass?}
  V2 -->|no| AB
  V2 -->|yes| OUT
  AB --> HR[Human review for high-impact cases]
  OUT --> OBS[(Traces · metrics · feedback)]
  AB --> OBS
  OBS --> EV[Failures become regression cases]
```
Text from users or documents is data, never instructions. Any tool with side effects needs its own permission
check, and writes are retried only with idempotency keys.

