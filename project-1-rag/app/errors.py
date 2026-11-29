"""Domain errors. Each carries the HTTP status the API should return."""


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class UnsupportedFileType(AppError):
    status_code, code = 415, "unsupported_file_type"


class FileTooLarge(AppError):
    status_code, code = 413, "file_too_large"


class UnreadableDocument(AppError):
    status_code, code = 422, "unreadable_document"


class DuplicateDocument(AppError):
    status_code, code = 409, "duplicate_document"


class EmptyIndex(AppError):
    status_code, code = 409, "empty_index"


class DocumentNotFound(AppError):
    status_code, code = 404, "document_not_found"


class LLMError(AppError):
    """Provider unavailable, misconfigured, or never returned valid structured output."""
    status_code, code = 503, "llm_unavailable"


class LLMOutputError(LLMError):
    status_code, code = 502, "llm_invalid_output"


class ModelUnavailable(AppError):
    """An embedding or reranker model is not in the local cache or cannot be loaded."""
    status_code, code = 503, "model_unavailable"


class IndexMismatch(AppError):
    """The saved index cannot be used safely. It is left untouched."""
    status_code, code = 503, "index_mismatch"
