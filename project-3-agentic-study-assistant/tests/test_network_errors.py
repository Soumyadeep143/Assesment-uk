"""The Gemini SDK raises httpx2 errors, not httpx ones; both must be retried, not crash the request."""
from types import SimpleNamespace

import httpx
import pytest

from app.services.llm import NETWORK_ERRORS, GeminiProvider, TransientProviderError


def provider_that_raises(error):
    def generate_content(**_):
        raise error

    provider = object.__new__(GeminiProvider)
    provider._types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: None)
    provider.model, provider.temperature = "m", 0.1
    provider._client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return provider


def sdk_errors():
    names = ["RemoteProtocolError", "ReadTimeout", "ConnectError"]
    errors = [getattr(httpx, name)("boom") for name in names]
    try:
        import httpx2
    except ImportError:
        return errors
    return errors + [getattr(httpx2, name)("boom") for name in names]


@pytest.mark.parametrize("error", sdk_errors(), ids=lambda e: f"{type(e).__module__}.{type(e).__name__}")
def test_network_errors_are_retryable(error):
    assert isinstance(error, NETWORK_ERRORS)
    with pytest.raises(TransientProviderError):
        provider_that_raises(error).complete("system", "user")
