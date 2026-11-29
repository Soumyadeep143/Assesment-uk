# Architecture: Document Q&A (RAG)

```mermaid
flowchart TD
  UI[Streamlit UI] -->|HTTP| API[FastAPI routes]
  CL[curl / Swagger] --> API
  API --> SVC[RAGService]

  subgraph ING[Ingestion]
    V[Validate type, size, content] --> X[Extract text: PyMuPDF / decode TXT]
    X --> D{Same file or filename?}
    D -->|yes| R409[409 duplicate]
    D -->|no| C[Clean and split by section, then recursively]
    C --> H[Merge identical chunks by text hash]
    H --> E[Embed new chunks]
    E --> S[(FAISS IndexFlatIP + metadata<br/>vectors.npy, meta.json)]
  end

  subgraph QRY[Question]
    RW[Rewrite follow-up using history] --> RK[Rank: dense, BM25 or hybrid RRF]
    RK --> RR[Optional cross-encoder rerank]
    RR --> G{Best cosine similarity<br/>at least MIN_SIMILARITY?}
    G -->|no| NF[not_found]
    G -->|yes| CF[Detect differing numbers between files]
    CF --> LLM[LLM: structured answer from numbered sources]
    LLM -->|unavailable| UN[503 with retrieved passages]
    LLM -->|not answerable| NF
    LLM --> VAL{Citations, quotes<br/>and numbers pass?}
    VAL -->|first failure| LLM
    VAL -->|second failure| NF
    VAL -->|yes| OK[answered, with citations and conflicts]
  end

  SVC --> V
  SVC --> RW
  S --> RK
```

## Components
| Module | Responsibility |
|---|---|
| `app/api` | HTTP parsing, status codes, degraded start when the model or index is unusable |
| `app/services/loaders.py` | file validation and text extraction |
| `app/services/chunking.py` | cleaning, headings, splitting |
| `app/services/embeddings.py` | Sentence Transformers and cross-encoder, local files only |
| `app/services/vector_store.py` | FAISS, BM25, duplicate chunks, persistence, reindexing |
| `app/services/retriever.py` | ranking, fusion, relevance gate, context budget |
| `app/services/generator.py` | prompts, follow-up rewrite, one regeneration |
| `app/services/grounding.py` | answer checks and numeric conflict heuristic |
| `app/services/llm.py` | provider interface, retries, schema validation |

## Data flow and trust
Uploaded text and the question are sent to the configured LLM provider. Source text is escaped and wrapped in
`<source>` tags, and the system prompt treats it as data. Vectors and chunk text stay on local disk.
Conversation history is held in memory only.
