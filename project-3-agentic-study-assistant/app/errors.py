class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class LLMError(AppError):
    status_code, code = 503, "llm_unavailable"


class LLMOutputError(LLMError):
    status_code, code = 502, "llm_invalid_output"


class ToolError(AppError):
    """A tool ran but its result failed validation."""
    status_code, code = 502, "tool_failed"


class SessionNotFound(AppError):
    status_code, code = 404, "session_not_found"


class FaultInjectionDisabled(AppError):
    status_code, code = 403, "fault_injection_disabled"
