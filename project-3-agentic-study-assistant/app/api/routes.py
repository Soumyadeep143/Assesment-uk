"""HTTP layer only."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..services.assistant import StudyAssistant

router = APIRouter()
SESSION = r"^[A-Za-z0-9_\-]+$"


class Fault(BaseModel):
    target: Literal["classifier", "study_plan", "explain_topic", "generate_quiz", "evaluate_answer"]
    mode: Literal["invalid_output", "provider_error", "wrong_shape"] = "invalid_output"
    times: int = Field(1, ge=1, le=3, description="number of attempts that fail")


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {
        "session_id": "demo", "message": "Make me a Python study plan, I have 10 hours."}})

    session_id: str = Field("default", min_length=1, max_length=64, pattern=SESSION)
    message: str = Field(max_length=10000)
    simulate_failure: Optional[Fault] = None


class TraceStep(BaseModel):
    node: str
    decision: str
    reason: str


class ToolOutput(BaseModel):
    action: str
    data: dict


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    status: Literal["ok", "needs_clarification", "recovered", "failed", "rejected"]
    outputs: list[ToolOutput]
    trace: list[TraceStep]


def assistant(request: Request) -> StudyAssistant:
    return request.app.state.assistant


@router.get("/health", tags=["system"])
def health(agent: StudyAssistant = Depends(assistant)):
    return {"status": "ok", "llm_configured": agent.llm.configured, "llm_model": agent.settings.llm_model,
            "llm_message": agent.llm.not_configured_reason,
            "fault_injection": agent.settings.enable_fault_injection}


@router.get("/graph", tags=["system"], summary="The workflow as a Mermaid diagram, generated from the code")
def graph(agent: StudyAssistant = Depends(assistant)):
    return {"mermaid": agent.graph.get_graph().draw_mermaid()}


@router.post("/chat", response_model=ChatResponse, tags=["agent"])
def chat(body: ChatRequest, response: Response, agent: StudyAssistant = Depends(assistant)):
    fault = body.simulate_failure.model_dump() if body.simulate_failure else None
    result = agent.chat(body.session_id, body.message, fault)
    if result["status"] == "rejected":
        response.status_code = 422
    elif result["status"] == "failed":
        response.status_code = 503 if not agent.llm.configured else 502
    return ChatResponse(session_id=body.session_id, **result)


@router.get("/sessions/{session_id}", tags=["agent"], summary="Inspect conversation memory")
def session(session_id: str, agent: StudyAssistant = Depends(assistant)):
    return agent.memory(session_id)


@router.delete("/sessions/{session_id}", status_code=204, tags=["agent"])
def reset(session_id: str, agent: StudyAssistant = Depends(assistant)):
    agent.reset(session_id)
