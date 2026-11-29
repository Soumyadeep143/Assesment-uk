"""Environment-based configuration. Every value can be set in the environment or in `.env`."""
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: Literal["gemini", "openai_compatible"] = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: Optional[SecretStr] = None
    llm_api_key: Optional[SecretStr] = None
    llm_base_url: Optional[str] = None
    llm_timeout: float = Field(30.0, gt=0)
    llm_max_retries: int = Field(2, ge=0, le=5)
    llm_temperature: float = Field(0.3, ge=0, le=2)

    # Execution limits (per user turn)
    max_steps_per_turn: int = Field(3, ge=1, le=5)
    max_tool_attempts: int = Field(2, ge=1, le=3)
    max_clarification_rounds: int = Field(2, ge=1, le=4)
    max_message_chars: int = Field(2000, ge=100)
    max_history_messages: int = Field(12, ge=0)
    max_sessions: int = Field(500, ge=1)

    enable_fault_injection: bool = False     # for demonstrating recovery; keep off otherwise
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
