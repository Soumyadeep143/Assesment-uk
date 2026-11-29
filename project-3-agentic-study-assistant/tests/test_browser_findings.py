"""Regressions for problems found by testing the running app in a browser."""
import pytest

from app.graph.render import block, quiz_text
from tests.conftest import intent, mcq


def code_question(i):
    return {**mcq(i), "id": i, "question": "What does this print?\n\nfor i in range(3):\n    print(i)"}


def test_quiz_options_are_separate_lines_and_code_keeps_its_layout():
    text = quiz_text({"topic": "loops", "difficulty": "beginner", "questions": [code_question(1), code_question(2)]})
    assert "\n- A) opt1a\n- B) opt1b\n" in text
    assert "```\nfor i in range(3):\n    print(i)\n```" in text
    assert "\n**Q2.** What does this print?" in text       # the second question is not swallowed by the first


def quiz_agent(make_agent, tutor, count=3):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=count)]
    agent.chat("s", f"Quiz me on loops, {count} questions")
    return agent


@pytest.mark.parametrize("message, expected", [
    ("7A", "could not match"),
    ("1E 2F", "could not match"),
])
def test_unreadable_answers_explain_the_format(make_agent, tutor, message, expected):
    reply = quiz_agent(make_agent, tutor).chat("s", message)
    assert expected in reply["reply"] and "1, 2, 3" in reply["reply"]
    assert tutor.count("Classification") == 1


def test_graded_and_finished_questions_are_explained(make_agent, tutor):
    agent = quiz_agent(make_agent, tutor)
    agent.chat("s", "1A")
    assert "Question 1 is already graded" in agent.chat("s", "1B")["reply"]
    agent.chat("s", "2A 3A")
    assert "already finished" in agent.chat("s", "1A 2B 3C")["reply"]


def test_answers_without_a_quiz(make_agent, tutor):
    reply = make_agent().chat("s", "1A 2B")
    assert "no open quiz" in reply["reply"] and reply["status"] == "needs_clarification"


def test_a_plan_request_without_a_subject_asks_for_it(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("unclear")]
    reply = agent.chat("s", "Make me a study plan")
    assert reply["status"] == "needs_clarification" and "which subject" in reply["reply"]


@pytest.mark.parametrize("hours", ["0 hours", "-5 hours", "100000 hours"])
def test_impossible_hours_are_explained(make_agent, tutor, hours):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="physics")]
    reply = agent.chat("s", f"Make a study plan for physics, {hours}")
    assert reply["reply"].startswith("Study time has to be between") and tutor.count("PlanDraft") == 0


@pytest.mark.parametrize("message", ["Explain the ninth topic", "Quiz me on topic 7"])
def test_a_topic_that_is_not_in_the_plan_is_not_invented(make_agent, tutor, message):
    agent = make_agent()
    action = "explain_topic" if message.startswith("Explain") else "generate_quiz"
    tutor.intents = [intent("study_plan", subject="Python", available_hours=5), intent(action, topic="ninth topic")]
    agent.chat("s", "Python plan, 5 hours")
    reply = agent.chat("s", message)
    assert reply["status"] == "needs_clarification" and "Your plan has no" in reply["reply"]
    assert "1) Variables" in reply["reply"] and tutor.count("Explanation") + tutor.count("Quiz") == 0


def test_too_many_questions_is_disclosed(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="SQL", num_questions=50)]
    reply = agent.chat("s", "Give me 50 questions on SQL")
    assert "at most 10" in reply["reply"] and len(reply["outputs"][0]["data"]["questions"]) == 10


def test_a_stated_claim_is_checked_instead_of_asking_for_the_question(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("evaluate_answer")]
    reply = agent.chat("s", "Is it correct that 2+2=5?")
    assert reply["status"] == "ok" and tutor.count("Grade") == 1
    assert "Is this statement true: 2+2=5?" in tutor.log[-1][1]


def test_keyword_fallback_understands_exam_preparation(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    reply = agent.chat("s", "I need help preparing", {"target": "classifier", "mode": "provider_error", "times": 3})
    assert reply["status"] == "needs_clarification" and "which subject" in reply["reply"]


def test_an_example_that_starts_with_code_is_all_code():
    assert block("for i in range(3):\n    print(i)") == "```\nfor i in range(3):\n    print(i)\n```"
    assert block("Consider this code:\nx = 1").startswith("Consider this code:\n\n```")


def test_a_fallback_plan_is_remembered_like_any_plan(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    tutor.intents = [intent("study_plan", subject="SQL", topics=["joins", "indexes"], available_hours=4)]
    reply = agent.chat("s", "SQL plan covering joins and indexes, 4 hours",
                       {"target": "study_plan", "mode": "provider_error", "times": 3})
    assert reply["status"] == "recovered"
    profile = agent.memory("s")["profile"]
    assert profile["subject"] == "SQL" and profile["available_hours"] == 4
