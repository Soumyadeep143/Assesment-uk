"""Deliberate failures for demonstrating recovery. Reachable only when ENABLE_FAULT_INJECTION=true.

The faulty provider sits underneath the normal client, so the real retry, parsing and validation
code is what reacts to the failure."""
from .llm import LLMClient, TransientProviderError

MODES = ("invalid_output", "provider_error", "wrong_shape")


class FaultyProvider:
    def __init__(self, mode: str):
        self.mode = mode

    def complete(self, system: str, user: str) -> str:
        if self.mode == "provider_error":
            raise TransientProviderError("simulated provider outage")
        if self.mode == "wrong_shape":
            return '{"unexpected": "shape"}'
        return "Sure! Here is your answer, but it is not JSON."


def faulty_llm(mode: str) -> LLMClient:
    return LLMClient(FaultyProvider(mode), max_retries=1, sleep=lambda _: None)
