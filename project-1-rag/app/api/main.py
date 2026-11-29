"""Application factory and error handlers. Run: uvicorn app.api.main:app --port 8000"""
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..errors import AppError
from ..services.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder
from ..services.llm import build_llm
from ..services.rag_service import RAGService
from .routes import router

log = logging.getLogger("rag.api")


def build_service() -> RAGService:
    settings = get_settings()
    return RAGService(settings, SentenceTransformerEmbedder(settings.embedding_model), build_llm(settings),
                      CrossEncoderReranker(settings.reranker_model))


def create_app(service: Optional[RAGService] = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not hasattr(app.state, "service"):
            settings = get_settings()
            logging.basicConfig(level=settings.log_level.upper(),
                                format="%(asctime)s %(levelname)s %(name)s %(message)s")
            logging.getLogger("httpx").setLevel(logging.WARNING)
            try:
                app.state.service = build_service()
            except AppError as exc:     # start anyway, so /health can say what is wrong
                log.error("service unavailable: %s", exc.message)
                app.state.startup_error = exc
        yield

    app = FastAPI(title="Document Q&A (RAG)", version="1.0.0", lifespan=lifespan,
                  description="Upload PDF/TXT documents and ask grounded questions with citations.")
    if service is not None:
        app.state.service = service
    app.include_router(router)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "message": exc.message})

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "message": "Unexpected server error. See the server log."})

    return app


app = create_app()
