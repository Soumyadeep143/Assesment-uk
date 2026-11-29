"""End-to-end graph behaviour, including the three required scenarios, with a simulated model."""
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings
from app.services.assistant import StudyAssistant
from app.services.llm import TransientProviderError, build_llm
from tests.conftest import decisions, intent, mcq


def test_scenario_1_plan_then_quiz_from_context(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="Python", available_hours=10, difficulty="beginner"),
                     intent("generate_quiz", num_questions=3)]
    first = agent.chat("s", "Make me a Python study plan, 10 hours, beginner")
    assert first["status"] == "ok" and decisions(first, "execute_tool") == ["study_plan"]

    second = agent.chat("s", "Now quiz me on the second topic")
    data = second["outputs"][0]["data"]
    assert data["topic"] == "Functions" and len(data["questions"]) == 3
    assert "correct_answer" not in data["questions"][0]          # hidden until answered
    assert any("plan order" in t["reason"] for t in second["trace"])

    third = agent.chat("s", "1A 2A 3B")
    assert decisions(third, "classify_intent") == ["evaluate_answer"]
    assert tutor.count("Classification") == 2 and tutor.count("Grade") == 0    # scored in Python
    assert "Final score: 2/3" in third["reply"]


def test_scenario_2_clarify_then_continue(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan"), intent("unclear", subject="Statistics"),
                     intent("study_plan", available_hours=8)]
    first = agent.chat("s", "I need help preparing")
    assert first["status"] == "needs_clarification" and first["outputs"] == []
    assert tutor.count("PlanDraft") == 0
    assert agent.memory("s")["pending"]["missing"] == ["subject", "available_hours"]

    second = agent.chat("s", "it's for statistics")
    assert agent.memory("s")["pending"]["missing"] == ["available_hours"]

    third = agent.chat("s", "8 hours")
    assert third["status"] == "ok" and third["outputs"][0]["data"]["total_hours"] == 8
    assert third["outputs"][0]["data"]["subject"] == "Statistics"
    assert agent.memory("s")["pending"] is None


def test_scenario_3a_invalid_output_is_retried(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=5)]
    result = agent.chat("s", "quiz me on loops", {"target": "generate_quiz", "mode": "invalid_output", "times": 1})
    assert result["status"] == "ok"
    assert decisions(result, "validate_result") == ["retry", "accept"]
    assert len(result["outputs"][0]["data"]["questions"]) == 3     # simplified on retry


def test_scenario_3b_planner_falls_back(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    tutor.intents = [intent("study_plan", subject="SQL", topics=["joins", "indexes"], available_hours=4)]
    result = agent.chat("s", "plan SQL joins and indexes, 4 hours", {"target": "study_plan", "mode": "provider_error", "times": 3})
    assert result["status"] == "recovered" and "basic plan" in result["reply"]
    assert decisions(result, "execute_tool") == ["study_plan", "study_plan"]    # bounded at 2 attempts


def test_scenario_3c_total_failure_keeps_memory(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    tutor.intents = [intent("study_plan", subject="Python", available_hours=5), intent("explain_topic", topic="loops")]
    agent.chat("s", "plan Python, 5 hours")
    result = agent.chat("s", "explain loops", {"target": "explain_topic", "mode": "wrong_shape", "times": 2})
    assert result["status"] == "failed" and "unchanged" in result["reply"]
    assert agent.memory("s")["plan"]["subject"] == "Python"


def test_classifier_failure_falls_back_to_rules(make_agent, tutor):
    tutor.overrides["Classification"] = [TransientProviderError("x")] * 2
    result = make_agent().chat("s", "explain recursion")
    assert result["status"] == "ok" and result["outputs"][0]["action"] == "explain_topic"
    assert "fallback" in decisions(result, "classify_intent")


def test_two_actions_run_in_order(make_agent, tutor):
    tutor.intents = [intent("explain_topic", "generate_quiz", topic="functions", num_questions=2)]
    result = make_agent().chat("s", "explain functions then quiz me")
    assert [o["action"] for o in result["outputs"]] == ["explain_topic", "generate_quiz"]


def test_weak_quiz_result_triggers_revision(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=2)]
    agent.chat("s", "quiz me on loops")
    result = agent.chat("s", "1D 2D")
    assert [o["action"] for o in result["outputs"]] == ["evaluate_answer", "explain_topic"]
    assert "Because" in result["reply"] and tutor.count("Explanation") == 1
    assert "Question number 1" in tutor.log[-1][1]     # revision is told what was missed


def test_good_quiz_result_adds_nothing(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=2)]
    agent.chat("s", "quiz me on loops")
    assert [o["action"] for o in agent.chat("s", "1A 2A")["outputs"]] == ["evaluate_answer"]


def test_free_text_reply_to_a_short_question(make_agent, tutor):
    short = {"type": "short", "question": "What is a loop used for?", "correct_answer": "Repetition",
             "explanation": "Loops repeat."}
    tutor.overrides["Quiz"] = [{"topic": "loops", "difficulty": "beginner", "questions": [short, mcq(2)]}]
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=2), intent("evaluate_answer")]
    agent = make_agent()
    agent.chat("s", "quiz me on loops")
    result = agent.chat("s", "to do something many times")
    assert result["outputs"][0]["data"]["results"]["1"]["method"] == "llm"


def test_step_limit(make_agent, tutor):
    tutor.intents = [intent("explain_topic", "generate_quiz", topic="loops")]
    result = make_agent(max_steps_per_turn=1).chat("s", "explain loops and quiz me")
    assert len(result["outputs"]) == 1 and "stopped after 1 steps" in result["reply"]


def test_clarification_cannot_loop_forever(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("explain_topic")] * 4
    replies = [agent.chat("s", "explain") for _ in range(3)]
    assert [r["status"] for r in replies[:2]] == ["needs_clarification"] * 2
    assert "dropped that request" in replies[2]["reply"]
    assert agent.memory("s")["pending"] is None


def test_hours_default_after_two_questions(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="Go"), intent("study_plan"), intent("study_plan")]
    agent.chat("s", "plan for go")
    agent.chat("s", "not sure")
    result = agent.chat("s", "really not sure")
    assert result["outputs"][0]["data"]["total_hours"] == 10
    assert any("assumed 10 hours" in t["reason"] for t in result["trace"])


def test_changing_topic_drops_the_pending_question(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan"), intent("explain_topic", topic="recursion")]
    agent.chat("s", "help me prepare")
    result = agent.chat("s", "actually just explain recursion")
    assert result["outputs"][0]["action"] == "explain_topic" and agent.memory("s")["pending"] is None


@pytest.mark.parametrize("action", ["greeting", "out_of_scope"])
def test_no_tool_call_when_none_is_needed(make_agent, tutor, action):
    tutor.intents = [intent(action)]
    result = make_agent().chat("s", "something")
    assert result["outputs"] == [] and len(tutor.log) == 1


def test_sessions_are_isolated(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="Python", available_hours=5), intent("generate_quiz")]
    agent.chat("a", "plan")
    assert agent.chat("b", "quiz me")["status"] == "needs_clarification"


def test_least_recently_used_session_is_forgotten(make_agent, tutor):
    agent = make_agent(max_sessions=1)
    tutor.intents = [intent("greeting"), intent("greeting")]
    agent.chat("a", "hi")
    agent.chat("b", "hi")
    with pytest.raises(Exception, match="No session"):
        agent.memory("a")


# --- API ----------------------------------------------------------------------
def test_api_flow_and_status_codes(make_agent, tutor):
    c = TestClient(create_app(make_agent()))
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=1)]
    r = c.post("/chat", json={"session_id": "x", "message": "quiz me on loops"})
    assert r.status_code == 200 and "correct_answer" not in r.text
    assert c.get("/sessions/x").json()["quiz"]["questions"]
    assert c.delete("/sessions/x").status_code == 204
    assert c.get("/sessions/x").status_code == 404
    assert c.post("/chat", json={"session_id": "x", "message": "  "}).status_code == 422
    assert c.post("/chat", json={"session_id": "x", "message": "a" * 3000}).status_code == 422
    assert c.post("/chat", json={"session_id": "bad id", "message": "hi"}).status_code == 422
    fault = {"target": "study_plan"}
    assert c.post("/chat", json={"message": "hi", "simulate_failure": fault}).status_code == 403
    assert "classify_intent" in c.get("/graph").json()["mermaid"]
    assert c.get("/docs").status_code == 200


def test_api_without_a_key_explains_itself():
    settings = Settings(_env_file=None, gemini_api_key=None)
    c = TestClient(create_app(StudyAssistant(build_llm(settings), settings)))
    assert c.get("/health").json()["llm_configured"] is False
    r = c.post("/chat", json={"message": "explain recursion"})
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["reply"]


@pytest.mark.parametrize("message", ["can you check my answers once I'm done?", "wait, I am not ready",
                                     "is this graded"])
def test_a_non_answer_is_never_graded(make_agent, tutor, message):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=2), intent("evaluate_answer")]
    agent.chat("s", "quiz me on loops")
    result = agent.chat("s", message)
    assert result["status"] == "needs_clarification" and result["outputs"] == []
    assert "Final score: 2/2" in agent.chat("s", "1A 2A")["reply"]          # the quiz is still intact


def test_option_text_is_accepted_as_an_answer(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=1), intent("evaluate_answer")]
    agent.chat("s", "quiz me on loops")
    assert "Final score: 1/1" in agent.chat("s", "opt1a")["reply"]


def test_depth_words_do_not_become_the_only_topic(make_agent, tutor):
    tutor.intents = [intent("study_plan", subject="Python", topics=["basics"], available_hours=10)]
    result = make_agent().chat("s", "learn python basics in 10 hours")
    assert [s["topic"] for s in result["outputs"][0]["data"]["sessions"]] == ["Variables", "Functions", "Loops"]


def test_one_topic_plan_is_rejected_and_retried(make_agent, tutor):
    thin = {"topics": [{"topic": "Python", "weight": 1, "objectives": ["learn it"]}], "learning_objectives": ["x"]}
    tutor.overrides["PlanDraft"] = [thin]
    tutor.intents = [intent("study_plan", subject="Python", available_hours=10)]
    result = make_agent().chat("s", "plan Python, 10 hours")
    assert decisions(result, "validate_result") == ["retry", "accept"]


def test_student_is_told_when_a_quiz_was_shortened(make_agent, tutor):
    agent = make_agent(enable_fault_injection=True)
    tutor.intents = [intent("generate_quiz", topic="loops", num_questions=5)]
    result = agent.chat("s", "quiz", {"target": "generate_quiz", "mode": "invalid_output", "times": 1})
    assert "only prepare 3 of the 5" in result["reply"]


# ---- Bug 4: a new study plan reused details from the previous subject
def plan_after_python(make_agent, tutor, message, second):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="Python", available_hours=40, difficulty="advanced",
                            goal="pass an interview"), second]
    agent.chat("s", "plan python, 40 hours, advanced, to pass an interview")
    return agent, agent.chat("s", message)


def test_new_subject_does_not_reuse_hours(make_agent, tutor):
    agent, result = plan_after_python(make_agent, tutor, "now plan history", intent("study_plan", subject="History"))
    assert result["status"] == "needs_clarification" and result["outputs"] == []
    assert agent.memory("s")["pending"]["missing"] == ["available_hours"]


def test_new_subject_does_not_inherit_goal_or_level(make_agent, tutor):
    agent, result = plan_after_python(make_agent, tutor, "plan history, 6 hours",
                                      intent("study_plan", subject="History", available_hours=6))
    data = result["outputs"][0]["data"]
    assert (data["total_hours"], data["difficulty"]) == (6, "beginner") and "interview" not in data["goal"]
    profile = agent.memory("s")["profile"]
    assert "goal" not in profile and profile["subject"] == "History"


@pytest.mark.parametrize("message", ["make a new study plan", "I want another plan", "make me a study plan"])
def test_unrelated_new_request_asks_again(make_agent, tutor, message):
    _, result = plan_after_python(make_agent, tutor, message, intent("study_plan"))
    assert result["status"] == "needs_clarification"


@pytest.mark.parametrize("message,second", [
    ("update my plan, make it easier", intent("study_plan", difficulty="beginner")),
    ("redo the Python plan for a beginner", intent("study_plan", subject="Python", difficulty="beginner")),
])
def test_explicit_continuation_keeps_the_previous_values(make_agent, tutor, message, second):
    _, result = plan_after_python(make_agent, tutor, message, second)
    data = result["outputs"][0]["data"]
    assert (data["subject"], data["total_hours"], data["difficulty"]) == ("Python", 40, "beginner")
    assert data["goal"] == "pass an interview"


def test_continuation_can_change_the_hours(make_agent, tutor):
    _, result = plan_after_python(make_agent, tutor, "change my plan to 20 hours",
                                  intent("study_plan", available_hours=20))
    assert result["outputs"][0]["data"]["total_hours"] == 20


# ---- user report: the classifier copied earlier details, and "ai/ml" became two bare topics
def test_values_the_student_did_not_type_are_ignored(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="java", available_hours=9),
                     intent("study_plan", subject="java", available_hours=9)]      # copied from history
    agent.chat("s", "java study plan, 9 hours")
    result = agent.chat("s", "goa plan")
    assert result["status"] == "needs_clarification" and result["outputs"] == []


def test_answer_to_a_pending_question_cannot_change_the_subject(make_agent, tutor):
    agent = make_agent()
    tutor.intents = [intent("study_plan", subject="python", available_hours=30),
                     intent("study_plan", topics=["ai", "ml"]),
                     intent("study_plan", subject="python", available_hours=50)]
    agent.chat("s", "python study plan, 30 hours")
    agent.chat("s", "ai/ml")
    result = agent.chat("s", "50")
    assert result["outputs"][0]["data"]["subject"] == "ai/ml"


@pytest.mark.parametrize("slots", [{"subject": "ai/ml", "topics": ["ai/ml"]}, {"topics": ["ai", "ml"]}])
def test_the_subject_is_not_also_treated_as_a_topic_list(slots):
    from app.agents.policy import tidy_topics
    tidy = tidy_topics(dict(slots), "ai/ml study plan for 50 hours")
    assert tidy["subject"] == "ai/ml" and tidy["topics"] == []


@pytest.mark.parametrize("value,message,kept", [
    ("statistics", "It's for my statistics exam.", True), ("machine learning", "an ML roadmap", True),
    ("java", "goa plan", False), ("C++", "plan for c++", True)])
def test_grounding_of_text_values(value, message, kept):
    from app.agents.policy import ground
    assert ("subject" in ground({"subject": value}, message)) is kept


@pytest.mark.parametrize("message,kept", [("9", True), ("Twelve hours.", True), ("half an hour", True),
                                          ("goa plan", False), ("more hours please", False)])
def test_grounding_of_hours(message, kept):
    from app.agents.policy import ground
    assert ("available_hours" in ground({"available_hours": 9}, message)) is kept
