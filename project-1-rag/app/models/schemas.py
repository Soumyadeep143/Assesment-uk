"""Request and response models of the public API."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class DocumentInfo(BaseModel):
    doc_id: str
    filename: str
    pages: int
    size_bytes: int
    uploaded_at: str
    chunk_count: int
    duplicate_chunks: int = 0


class UploadResult(BaseModel):
    filename: str
    ok: bool
    document: Optional[DocumentInfo] = None
    error: Optional[str] = None
    message: Optional[str] = None
    status_code: int = 201


class UploadResponse(BaseModel):
    results: list[UploadResult]


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {
        "question": "How many days of annual leave do employees get?", "session_id": "demo"}})

    question: str = Field(min_length=1, max_length=2000)
    session_id: str = Field("default", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    top_k: Optional[int] = Field(None, ge=1, le=20)
    min_similarity: Optional[float] = Field(None, ge=-1, le=1)
    retrieval_mode: Optional[Literal["dense", "bm25", "hybrid"]] = None
    rerank: Optional[bool] = None
    doc_ids: Optional[list[str]] = Field(None, description="Restrict the search to these documents")


class Citation(BaseModel):
    source: int
    filename: str
    page: int
    section: str
    snippet: str
    similarity: float
    also_in: list[str] = []


class RetrievedChunk(BaseModel):
    filename: str
    page: int
    section: str
    similarity: float
    rerank_score: Optional[float] = None
    used_as_context: bool


class QueryResponse(BaseModel):
    status: Literal["answered", "not_found", "llm_unavailable"]
    answer: str
    citations: list[Citation] = []
    conflicts: list[str] = []
    abstention_reason: Optional[Literal["no_relevant_passage", "model_found_no_answer", "failed_validation"]] = None
    standalone_question: str
    retrieved: list[RetrievedChunk] = []
    warnings: list[str] = []


class ErrorResponse(BaseModel):
    error: str
    message: str


class Health(BaseModel):
    status: str                      # "ok" or "unavailable"
    documents: int = 0
    chunks: int = 0
    embedding_model: str = ""
    llm_configured: bool = False
    llm_model: str = ""
    llm_message: str = ""
    error: str = ""                  # why the service could not start


class RetrievalConfig(BaseModel):
    """Server defaults, used for any field a query leaves out."""
    retrieval_mode: str
    top_k: int
    min_similarity: float
    rerank: bool
