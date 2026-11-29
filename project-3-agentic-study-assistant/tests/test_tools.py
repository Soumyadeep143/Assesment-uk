"""Deterministic logic and the four tools in isolation."""
import pytest

from app.agents.classifier import keyword_classify, parse_quiz_answers, resolve_topic
from app.errors import LLMOutputError, ToolError
from app.services.llm import LLMClient
from app.state.schemas import Slots
from app.tools import evaluator, planner, quiz
from tests.conftest import PLAN, mcq


def client(tutor):
    return LLMClient(tutor, max_retries=0)


@pytest.mark.parametrize("weights,total", [([1, 2, 2], 10), ([5, 1, 1, 1], 3), ([1] * 7, 2), ([3, 3, 3], 1)])
def test_hours_add_up_exactly_and_follow_weights(weights, total):
    hours = planner.allocate_hours(weights, total)
    assert sum(hours) == pytest.approx(total)
    assert all(h >= planner.UNIT for h in hours)
    assert hours[weights.index(max(weights))] == max(hours)


def test_plan_tool_output(tutor):
    plan = planner.run(client(tutor), planner.PlanInput(subject="Python", available_hours=10, topics=["loops"]))
    assert [s.topic for s in plan.sessions] == ["Variables", "Functions", "Loops"]
    assert plan.total_hours == 10 and plan.sessions[0].objectives and plan.learning_objectives


def test_plan_must_cover_requested_topics(tutor):
    with pytest.raises(ToolError, match="decorators"):
        planner.run(client(tutor), planner.PlanInput(subject="Python", available_hours=5, topics=["decorators"]))


def test_plan_with_too_little_time_trims_topics():
    draft = planner.PlanDraft(**PLAN)
    plan = planner.assemble(planner.PlanInput(subject="P", available_hours=0.5), draft)
    assert len(plan.sessions) == 2 and plan.notes


def test_fallback_plan_needs_topics():
    assert planner.fallback(planner.PlanInput(subject="P", available_hours=4)) is None
    plan = planner.fallback(planner.PlanInput(subject="P", available_hours=4, topics=["a", "b"]))
    assert plan.is_fallback and [s.hours for s in plan.sessions] == [2, 2]


def make_quiz(*questions):
    return quiz.Quiz(topic="t", difficulty="beginner", questions=list(questions))


def test_quiz_answers_are_normalised_to_letters():
    q = mcq(1)
    q["options"] = ["A) red", "B) green", "C) blue", "D) black"]
    q["correct_answer"] = "blue"
    assert quiz.validate(make_quiz(q), 1).questions[0].correct_answer == "C"
    q2 = {**mcq(2), "correct_answer": "b) opt2b"}
    assert quiz.validate(make_quiz(q2), 1).questions[0].correct_answer == "B"


@pytest.mark.parametrize("bad,expected,message", [
    ([mcq(1)], 2, "expected 2"),
    ([mcq(1), mcq(1)], 2, "identical"),
    ([{**mcq(1), "options": ["a", "a", "b", "c"]}], 1, "4 different"),
    ([{**mcq(1), "correct_answer": "E"}], 1, "not one of the options"),
])
def test_invalid_quizzes_are_rejected(bad, expected, message):
    with pytest.raises(ToolError, match=message):
        quiz.validate(make_quiz(*bad), expected)


def test_mcq_is_scored_without_the_llm(tutor):
    base = dict(question="q?", correct_answer="B", options=["one", "two", "three", "four"])
    for answer, score in [("b", 1), ("(B)", 1), ("two", 1), ("A", 0), ("banana", 0), ("", 0)]:
        result = evaluator.run(client(tutor), evaluator.EvalInput(student_answer=answer, **base))
        assert (result.score, result.method) == (score, "deterministic"), answer
    assert tutor.log == []


def test_free_text_uses_llm_and_derives_the_verdict(tutor):
    result = evaluator.run(client(tutor), evaluator.EvalInput(
        question="What is a list?", correct_answer="An ordered mutable collection", student_answer="a box"))
    assert (result.method, result.verdict, result.score) == ("llm", "partial", 0.5)


def test_out_of_range_score_is_rejected(tutor):
    tutor.overrides["Grade"] = [{"score": 7, "explanation": "great job"}] * 2
    with pytest.raises(LLMOutputError):
        evaluator.run(client(tutor), evaluator.EvalInput(question="q", student_answer="x"))


QUIZ = {"questions": [{"id": 1, "type": "mcq"}, {"id": 2, "type": "mcq"}, {"id": 3, "type": "short"}], "results": {}}


@pytest.mark.parametrize("message,expected", [
    ("1B 2C", {"1": "B", "2": "C"}),
    ("1) b, 2) d", {"1": "B", "2": "D"}),
    ("My answers are B, C", {"1": "B", "2": "C"}),
    ("a", {"1": "A"}),
    ("explain loops", {}),
    ("Give me a quiz", {}),
    ("I have 2 days", {}),
    ("9A", {}),
])
def test_quiz_answer_parser(message, expected):
    assert parse_quiz_answers(message, QUIZ) == expected


@pytest.mark.parametrize("message,topic", [
    ("quiz me on the second topic", "Functions"),
    ("quiz me on topic 3", "Loops"),
    ("test me on loops", "Loops"),
    ("now quiz me on one of the topics", "Variables"),
    ("quiz me on the last one", "Loops"),
    ("quiz me", None),
])
def test_topic_references(message, topic):
    plan = {"sessions": [{"topic": t} for t in ("Variables", "Functions", "Loops")]}
    assert resolve_topic(message, plan, None, [])[0] == topic


@pytest.mark.parametrize("message,actions", [
    ("make me a study plan for python", ["study_plan"]),
    ("explain recursion and then quiz me", ["explain_topic", "generate_quiz"]),
    ("hello!", ["greeting"]),
    ("hmm", ["unclear"]),
])
def test_keyword_fallback(message, actions):
    assert keyword_classify(message).actions == actions


def test_slot_cleaning():
    s = Slots(available_hours="about 12 hrs", difficulty="Easy", num_questions=99, topic="   ")
    assert (s.available_hours, s.difficulty, s.num_questions, s.topic) == (12, "beginner", 10, None)
