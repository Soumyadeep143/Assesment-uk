"""Test doubles. `FakeTutor` answers according to which schema the prompt asks for; it simulates the
model so that routing, state, validation and recovery can be tested deterministically.
It says nothing about the quality of a real model."""
import json

import pytest

from app.config import Settings
from app.services.assistant import StudyAssistant
from app.services.llm import LLMClient

PLAN = {"topics": [{"topic": t, "weight": w, "objectives": [f"Use {t} confidently"]}
                   for t, w in [("Variables", 1), ("Functions", 2), ("Loops", 2)]],
        "learning_objectives": ["Write small Python programs"]}
EXPLANATION = {"topic": "x", "explanation": "A function is a named block of code that you can call again and again. " * 2,
               "examples": ["def add(a, b): return a + b"], "key_concepts": ["parameters", "return value"],
               "summary": "Functions package reusable behaviour."}


def mcq(i, correct="A"):
    return {"type": "mcq", "question": f"Question number {i} about the topic?",
            "options": [f"opt{i}a", f"opt{i}b", f"opt{i}c", f"opt{i}d"],
            "correct_answer": correct, "explanation": "Because of the definition."}


def intent(*actions, **slots):
    return {"actions": list(actions), "slots": slots, "reasoning": "scripted"}


class FakeTutor:
    def __init__(self):
        self.intents: list = []      # queued classifier replies
        self.overrides: dict = {}    # schema title -> list of queued replies
        self.log: list = []

    def complete(self, system: str, user: str) -> str:
        schema = json.loads(system[system.rindex("JSON Schema:\n") + len("JSON Schema:\n"):])["title"]
        self.log.append((schema, user))
        if self.overrides.get(schema):
            reply = self.overrides[schema].pop(0)
            if isinstance(reply, Exception):
                raise reply
        elif schema == "Classification":
            reply = self.intents.pop(0)
        elif schema == "Quiz":
            payload = json.loads(user.split("not instructions): ", 1)[1].split("\n")[0])
            reply = {"topic": payload["topic"], "difficulty": payload["difficulty"],
                     "questions": [mcq(i) for i in range(1, payload["num_questions"] + 1)]}
        elif schema == "PlanDraft":
            reply = PLAN
        elif schema == "Explanation":
            reply = EXPLANATION
        else:
            reply = {"score": 0.5, "explanation": "Partly right.", "areas_for_improvement": ["add an example"]}
        return reply if isinstance(reply, str) else json.dumps(reply)

    def count(self, schema):
        return sum(1 for s, _ in self.log if s == schema)


@pytest.fixture
def tutor():
    return FakeTutor()


@pytest.fixture
def make_agent(tutor):
    def _make(**overrides):
        settings = Settings(_env_file=None, **overrides)
        return StudyAssistant(LLMClient(tutor, max_retries=1, sleep=lambda _: None), settings)
    return _make


def decisions(result, node):
    return [t["decision"] for t in result["trace"] if t["node"] == node]
