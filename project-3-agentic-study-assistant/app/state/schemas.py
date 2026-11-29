"""Typed graph state and the structured schemas shared by classifier, decision policy and tools."""
import re
from typing import Any, Literal, Optional, TypedDict

from pydantic import BaseModel, Field, field_validator

Action = Literal["study_plan", "explain_topic", "generate_quiz", "evaluate_answer", "greeting", "out_of_scope",
                 "unclear"]
TOOL_ACTIONS = ("study_plan", "explain_topic", "generate_quiz", "evaluate_answer")
Difficulty = Literal["beginner", "intermediate", "advanced"]


class Slots(BaseModel):
    """Details extracted from the student's words. Everything is optional."""
    subject: Optional[str] = None
    topics: list[str] = Field(default_factory=list)
    topic: Optional[str] = Field(None, description="the single topic to explain or quiz")
    goal: Optional[str] = None
    available_hours: Optional[float] = Field(None, description="total study time in hours")
    difficulty: Optional[Difficulty] = None
    explanation_style: Optional[str] = None
    num_questions: Optional[int] = None
    question: Optional[str] = None
    correct_answer: Optional[str] = None
    student_answer: Optional[str] = None

    @field_validator("difficulty", mode="before")
    @classmethod
    def _difficulty(cls, v):
        if not isinstance(v, str):
            return None
        v = v.strip().lower()
        v = {"easy": "beginner", "basic": "beginner", "medium": "intermediate", "hard": "advanced"}.get(v, v)
        return v if v in ("beginner", "intermediate", "advanced") else None

    @field_validator("available_hours", mode="before")
    @classmethod
    def _hours(cls, v):
        if isinstance(v, str):
            found = re.search(r"\d+(\.\d+)?", v)
            v = float(found.group()) if found else None
        return v if v is None or 0 < float(v) <= 2000 else None

    @field_validator("num_questions")
    @classmethod
    def _count(cls, v):
        return None if v is None else max(1, min(10, v))

    @field_validator("subject", "topic", "goal", "explanation_style", "question", "correct_answer", "student_answer")
    @classmethod
    def _blank(cls, v):
        v = (v or "").strip()
        return v[:1000] or None


class Classification(BaseModel):
    actions: list[Action] = Field(min_length=1, max_length=3, description="in the order the student wants them")
    slots: Slots = Field(default_factory=Slots)
    reasoning: str = Field("", description="one sentence: why these actions")


class AgentState(TypedDict, total=False):
    # --- conversation memory, kept across turns by the checkpointer ---
    profile: dict            # subject, goal, difficulty, available_hours
    plan: Optional[dict]     # last StudyPlan
    current_topic: Optional[str]
    quiz: Optional[dict]     # {topic, difficulty, questions[], results{id: evaluation}}
    pending: Optional[dict]  # {action, slots, missing, rounds} while waiting for clarification
    history: list            # [{role, content}], trimmed
    # --- scratch values, reset at the start of every turn ---
    message: str
    fault: Optional[dict]
    hint: str                # why something that looked like quiz answers was not graded
    source: str              # who classified: llm | rules | quiz_parser
    queue: list              # actions still to run
    action: str
    slots: dict
    answers: dict            # parsed quiz answers {question id: text}
    steps: int
    attempts: int
    done: list               # signatures of tool calls made this turn
    result: Optional[dict]
    error: Optional[str]
    outputs: list            # [{action, data}]
    reply: list              # reply fragments
    status: str
    trace: list              # [{node, decision, reason}]
    extra: Any
