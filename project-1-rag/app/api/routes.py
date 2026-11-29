"""HTTP layer only: parse requests, call the service, choose status codes."""
from fastapi import APIRouter, Depends, File, Request, Response, UploadFile

from ..errors import AppError, FileTooLarge
from ..models.schemas import (DocumentInfo, ErrorResponse, Health, QueryRequest, QueryResponse, RetrievalConfig,
                              UploadResponse, UploadResult)
from ..services.rag_service import RAGService

router = APIRouter()


def service(request: Request) -> RAGService:
    failure = getattr(request.app.state, "startup_error", None)
    if failure:
        raise failure
    return request.app.state.service


def errors(*codes: int) -> dict:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get("/health", response_model=Health, tags=["system"])
def health(request: Request):
    failure = getattr(request.app.state, "startup_error", None)
    if failure:
        return Health(status="unavailable", error=failure.message)
    rag = service(request)
    return Health(status="ok", documents=len(rag.store.documents), chunks=len(rag.store.chunks),
                  embedding_model=rag.store.embedder.name, llm_configured=rag.llm.configured,
                  llm_model=rag.settings.llm_model, llm_message=rag.llm.not_configured_reason)


@router.get("/config", response_model=RetrievalConfig, tags=["system"])
def config(rag: RAGService = Depends(service)):
    s = rag.settings
    return RetrievalConfig(retrieval_mode=s.retrieval_mode, top_k=s.top_k, min_similarity=s.min_similarity,
                           rerank=s.rerank_enabled)


@router.post("/documents", response_model=UploadResponse, status_code=201, tags=["documents"],
             responses={207: {"description": "Some files failed"}, **errors(409, 413, 415, 422)},
             summary="Upload one or more PDF/TXT files")
def upload(response: Response, files: list[UploadFile] = File(...), rag: RAGService = Depends(service)):
    s = rag.settings
    if len(files) > s.max_files_per_upload:
        raise FileTooLarge(f"At most {s.max_files_per_upload} files per upload.")
    results = []
    for upload_file in files:
        name = upload_file.filename or ""
        try:
            data = upload_file.file.read(int(s.max_file_mb * 1024 * 1024) + 1)  # never read more than limit + 1
            results.append(UploadResult(filename=name, ok=True, document=rag.ingest(name, data)))
        except AppError as exc:
            results.append(UploadResult(filename=name, ok=False, error=exc.code, message=exc.message,
                                        status_code=exc.status_code))
    failed = [r for r in results if not r.ok]
    if failed:
        response.status_code = 207 if len(failed) < len(results) else failed[0].status_code
    return UploadResponse(results=results)


@router.get("/documents", response_model=list[DocumentInfo], tags=["documents"])
def list_documents(rag: RAGService = Depends(service)):
    return rag.list_documents()


@router.delete("/documents/{doc_id}", status_code=204, tags=["documents"], responses=errors(404))
def delete_document(doc_id: str, rag: RAGService = Depends(service)):
    rag.delete(doc_id)


@router.post("/query", response_model=QueryResponse, tags=["questions"], responses=errors(404, 409, 422))
def query(body: QueryRequest, response: Response, rag: RAGService = Depends(service)):
    result = rag.query(body)
    if result.status == "llm_unavailable":
        response.status_code = 503  # body still carries the retrieved passages
    return result


@router.delete("/sessions/{session_id}", status_code=204, tags=["questions"])
def clear_session(session_id: str, rag: RAGService = Depends(service)):
    rag.clear_history(session_id)
