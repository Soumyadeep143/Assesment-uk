"""FastAPI application. Run: uvicorn app.api.main:app --port 8001"""
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..errors import AppError
from ..services.assistant import StudyAssistant
from ..services.llm import build_llm
from .routes import router

log = logging.getLogger("study.api")


def create_app(assistant: Optional[StudyAssistant] = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not hasattr(app.state, "assistant"):
            settings = get_settings()
            logging.basicConfig(level=settings.log_level.upper(),
                                format="%(asctime)s %(levelname)s %(name)s %(message)s")
            logging.getLogger("httpx").setLevel(logging.WARNING)
            app.state.assistant = StudyAssistant(build_llm(settings), settings)
        yield

    app = FastAPI(title="Agentic AI Study Assistant", version="1.0.0", lifespan=lifespan,
                  description="A LangGraph agent that plans, explains, quizzes and grades.")
    if assistant is not None:
        app.state.assistant = assistant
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
