"""Replaceable LLM providers behind one interface, plus validated structured output.

A provider only turns (system, user) into text. Retries, backoff, JSON parsing, schema validation
and the single repair round live in `LLMClient`, so they behave the same for every provider.
"""
import json
import logging
import random
import re
import time
from typing import Callable, Optional, Protocol, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..config import Settings
from ..errors import LLMError, LLMOutputError

log = logging.getLogger("study.llm")
T = TypeVar("T", bound=BaseModel)

# Recent google-genai releases send requests with httpx2, whose errors are not httpx errors.
try:
    import httpx2
    NETWORK_ERRORS = (httpx.HTTPError, httpx2.HTTPError)
except ImportError:
    NETWORK_ERRORS = (httpx.HTTPError,)


class TransientProviderError(Exception):
    """Worth retrying: timeout, connection problem, 429 or 5xx."""


class Provider(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class GeminiProvider:
    def __init__(self, api_key: str, model: str, timeout: float, temperature: float):
        from google import genai
        from google.genai import types
        self._types, self.model, self.temperature = types, model, temperature
        self._client = genai.Client(api_key=api_key,
                                    http_options=types.HttpOptions(timeout=int(timeout * 1000)))

    def complete(self, system: str, user: str) -> str:
        from google.genai import errors
        config = self._types.GenerateContentConfig(
            system_instruction=system, temperature=self.temperature, response_mime_type="application/json")
        try:
            response = self._client.models.generate_content(model=self.model, contents=user, config=config)
        except errors.APIError as exc:
            if exc.code == 429 or (exc.code or 0) >= 500:
                raise TransientProviderError(f"Gemini HTTP {exc.code}") from exc
            raise LLMError(f"Gemini rejected the request (HTTP {exc.code}). "
                           "Check GEMINI_API_KEY and LLM_MODEL.") from exc
        except NETWORK_ERRORS as exc:
            raise TransientProviderError(type(exc).__name__) from exc
        return response.text or ""


class OpenAICompatibleProvider:
    """Any /chat/completions endpoint (OpenAI, Groq, Ollama, vLLM...)."""

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float, temperature: float,
                 transport: Optional[httpx.BaseTransport] = None):
        self.model, self.temperature = model, temperature
        self._http = httpx.Client(base_url=base_url.rstrip("/") + "/", timeout=timeout,
                                  headers={"Authorization": f"Bearer {api_key}"}, transport=transport)

    def complete(self, system: str, user: str) -> str:
        try:
            r = self._http.post("chat/completions", json={
                "model": self.model, "temperature": self.temperature,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(type(exc).__name__) from exc
        if r.status_code == 429 or r.status_code >= 500:
            raise TransientProviderError(f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise LLMError(f"Provider rejected the request (HTTP {r.status_code}). Check the key and model.")
        try:
            return r.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise TransientProviderError("malformed provider response") from exc


def parse_json_object(text: str) -> str:
    """Strip code fences or prose around the outermost JSON object."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.MULTILINE)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


class LLMClient:
    def __init__(self, provider: Optional[Provider], max_retries: int = 2,
                 sleep: Callable[[float], None] = time.sleep, not_configured_reason: str = ""):
        self.provider, self.max_retries, self._sleep = provider, max_retries, sleep
        self.not_configured_reason = not_configured_reason

    @property
    def configured(self) -> bool:
        return self.provider is not None

    def _complete(self, system: str, user: str) -> str:
        if self.provider is None:
            raise LLMError(self.not_configured_reason or "No LLM provider is configured.")
        last = ""
        for attempt in range(self.max_retries + 1):
            try:
                return self.provider.complete(system, user)
            except TransientProviderError as exc:
                last = str(exc)
                log.warning("transient LLM error (attempt %d/%d): %s", attempt + 1, self.max_retries + 1, last)
                if attempt < self.max_retries:
                    self._sleep(min(2 ** attempt * 2, 20) + random.random())
        raise LLMError(f"The language model is unavailable after {self.max_retries + 1} attempts ({last}).")

    def structured(self, system: str, user: str, schema: Type[T]) -> T:
        """Return an instance of `schema`, allowing exactly one repair round."""
        system = (f"{system}\n\nReply with a single JSON object that matches this JSON Schema:\n"
                  f"{json.dumps(schema.model_json_schema())}")
        prompt = user
        for attempt in range(2):
            raw = self._complete(system, prompt)
            try:
                return schema.model_validate_json(parse_json_object(raw))
            except ValidationError as exc:
                log.warning("invalid structured output (attempt %d)", attempt + 1)
                problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
                prompt = f"{user}\n\nYour previous reply was invalid ({problems}). Return corrected JSON only."
        raise LLMOutputError("The language model returned invalid structured output twice.")


def build_llm(settings: Settings) -> LLMClient:
    """Never raises for a missing key: retrieval stays usable and generation reports the reason."""
    if settings.llm_provider == "gemini":
        if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value().strip():
            return LLMClient(None, not_configured_reason=(
                "GEMINI_API_KEY is not set. Add it to project-3-agentic-study-assistant/.env (see .env.example) and restart."))
        provider = GeminiProvider(settings.gemini_api_key.get_secret_value(), settings.llm_model,
                                  settings.llm_timeout, settings.llm_temperature)
    else:
        if not settings.llm_base_url or not settings.llm_api_key:
            return LLMClient(None, not_configured_reason="Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL.")
        provider = OpenAICompatibleProvider(settings.llm_base_url, settings.llm_api_key.get_secret_value(),
                                            settings.llm_model, settings.llm_timeout, settings.llm_temperature)
    return LLMClient(provider, max_retries=settings.llm_max_retries)
