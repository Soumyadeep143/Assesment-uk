"""Environment-based configuration. Every value can be set in the environment or in `.env`."""
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # LLM
    llm_provider: Literal["gemini", "openai_compatible"] = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: Optional[SecretStr] = None
    llm_api_key: Optional[SecretStr] = None        # openai_compatible only
    llm_base_url: Optional[str] = None             # openai_compatible only
    llm_timeout: float = Field(30.0, gt=0)
    llm_max_retries: int = Field(2, ge=0, le=5)
    llm_temperature: float = Field(0.1, ge=0, le=2)

    # Embeddings / reranking
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    rerank_enabled: bool = False

    # Chunking (characters)
    chunk_size: int = Field(900, ge=200, le=4000)
    chunk_overlap: int = Field(150, ge=0, le=1000)

    # Retrieval
    retrieval_mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    top_k: int = Field(4, ge=1, le=20)
    min_similarity: float = Field(0.48, ge=-1, le=1)   # calibrated for bge-small, see reports/
    context_margin: float = Field(0.12, ge=0, le=1)    # keep chunks scoring >= min_similarity - margin
    max_context_chars: int = Field(6000, ge=500)

    # Limits and storage
    max_file_mb: float = Field(10.0, gt=0)
    max_files_per_upload: int = Field(10, ge=1)
    max_pdf_pages: int = Field(300, ge=1)
    max_history_turns: int = Field(4, ge=0)
    index_dir: Path = ROOT / "data" / "index"
    persist_index: bool = True
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _check_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
