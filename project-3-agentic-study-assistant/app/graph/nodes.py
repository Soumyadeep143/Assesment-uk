"""Graph nodes and routing functions. Each node returns only the state keys it changes."""
import json
import logging
import re

from pydantic import ValidationError

from ..agents.classifier import (PLAN_REQUEST, classify_with_llm, keyword_classify, parse_quiz_answers,
                                 quiz_input_problem)
from ..agents.policy import clarification_question, ground, merge, prepare, tidy_topics
from ..config import Settings
from ..errors import LLMError, ToolError
from ..services.faults import faulty_llm
from ..services.llm import LLMClient
from ..state.schemas import TOOL_ACTIONS, AgentState, Slots
from ..tools import evaluator, explainer, planner, quiz as quiz_tool
from . import render

log = logging.getLogger("study.agent")

HELP = ("I can build a study plan, explain a topic, make a quiz, or check your answers. "
        "What would you like to do?")


def step(state: AgentState, node: str, decision: str, reason: str) -> list:
    log.info("session=%s node=%s decision=%s reason=%s", state.get("extra"), node, decision, reason)
    return state.get("trace", []) + [{"node": node, "decision": decision, "reason": reason}]


class Nodes:
    def __init__(self, llm: LLMClient, settings: Settings):
        self.llm, self.s = llm, settings

    # ------------------------------------------------------------ 1. input
    def validate_input(self, state: AgentState) -> dict:
        message = (state.get("message") or "").strip()
        fresh = {"message": message, "source": "", "queue": [], "action": "", "slots": {}, "answers": {},
                 "steps": 0, "attempts": 0, "done": [], "result": None, "error": None, "outputs": [], "reply": [],
                 "status": "ok", "trace": [], "hint": ""}
        if not message or len(message) > self.s.max_message_chars:
            problem = ("Please type a message." if not message else
                       f"That message is too long (limit {self.s.max_message_chars} characters).")
            return {**fresh, "status": "rejected", "reply": [problem],
                    "trace": step({**state, "trace": []}, "validate_input", "reject", problem)}
        return {**fresh, "trace": step({**state, "trace": []}, "validate_input", "accept", "non-empty, within limit")}

    def after_input(self, state: AgentState) -> str:
        return "respond" if state["status"] == "rejected" else "classify_intent"

    # ----------------------------------------------------------- 2. intent
    def classify_intent(self, state: AgentState) -> dict:
        message, quiz, pending = state["message"], state.get("quiz"), state.get("pending")
        answers = parse_quiz_answers(message, quiz)
        if answers:
            return {"answers": answers, "queue": ["evaluate_answer"], "source": "quiz_parser", "pending": None,
                    "trace": step(state, "classify_intent", "evaluate_answer",
                                  "the message consists of answers to the active quiz; no LLM call needed")}
        problem = None if pending else quiz_input_problem(message, quiz)
        if problem:
            return {"queue": ["quiz_hint"], "hint": problem, "source": "quiz_parser",
                    "trace": step(state, "classify_intent", "quiz_hint",
                                  "looks like quiz answers that cannot be graded; no LLM call needed")}
        context = {
            "pending_question": {"action": pending["action"], "missing": pending["missing"],
                                 "known": {k: v for k, v in pending["slots"].items() if v}} if pending else None,
            "plan_topics": [s["topic"] for s in state["plan"]["sessions"]] if state.get("plan") else [],
            "current_topic": state.get("current_topic"),
            "unanswered_quiz_question": next((q["question"] for q in quiz["questions"]
                                              if str(q["id"]) not in quiz["results"]), None) if quiz else None,
            "recent_messages": [m["content"][:200] for m in (state.get("history") or [])[-4:]],
        }
        try:
            fault = state.get("fault")
            llm = faulty_llm(fault["mode"]) if fault and fault["target"] == "classifier" else self.llm
            result, source = classify_with_llm(llm, message, context), "llm"
        except LLMError as exc:
            result, source = keyword_classify(message), "rules"
            trace = step(state, "classify_intent", "fallback", f"LLM classifier failed: {exc.message}")
            state = {**state, "trace": trace}

        actions, slots = list(dict.fromkeys(result.actions)), result.slots.model_dump()
        if actions == ["unclear"] and not pending and PLAN_REQUEST.search(message):
            actions = ["study_plan"]
        # The model sees earlier turns and sometimes copies their details. For plans, trust only what was typed now.
        if "study_plan" in actions or (pending and pending["action"] == "study_plan"):
            slots = {**Slots().model_dump(), **ground({k: v for k, v in slots.items() if v is not None}, message)}
            slots = tidy_topics(slots, message)
        # The rule fallback cannot read a bare reply such as "15 hours" or "recursion".
        if pending and (actions[0] in ("unclear", "out_of_scope", pending["action"])):
            if source == "rules" and actions[0] == "unclear":
                missing = pending["missing"][0]
                if missing in ("topic", "subject", "question", "student_answer"):
                    slots = merge(slots, {missing: message})
            actions = list(dict.fromkeys([pending["action"], *actions[1:], *pending.get("then", [])]))
            slots = merge(pending["slots"], slots)
            reason = f"continuing the pending '{pending['action']}' request with the new details"
        else:
            reason = result.reasoning or "classified from the message"
        return {"queue": actions, "slots": slots, "source": source,
                "trace": step(state, "classify_intent", " -> ".join(actions), f"[{source}] {reason}")}

    # ------------------------------------------------------- 3. decision
    def decide(self, state: AgentState) -> dict:
        queue = list(state["queue"])
        if not queue:
            return {"action": "finish", "trace": step(state, "decide", "finish", "no actions left")}
        action = queue.pop(0)
        if state["steps"] >= self.s.max_steps_per_turn:
            note = f"I stopped after {self.s.max_steps_per_turn} steps. Ask again for the rest."
            return {"action": "finish", "queue": [], "reply": state["reply"] + [note],
                    "trace": step(state, "decide", "finish", "step limit reached")}
        if action not in TOOL_ACTIONS:
            return {"action": action, "queue": queue,
                    "trace": step(state, "decide", action, "no tool is needed for this")}

        pending = state.get("pending")
        rounds = pending["rounds"] if pending and pending["action"] == action else 0
        answers = dict(state.get("answers") or {})
        memory = {**state, "quizzed": (state.get("profile") or {}).get("quizzed", [])}
        decision = prepare(action, state["slots"], memory, state["message"], answers,
                           force_defaults=rounds >= self.s.max_clarification_rounds, asked_before=rounds > 0)
        why = "; ".join(decision.reasons) or "all required details are available"
        if decision.missing:
            if rounds >= self.s.max_clarification_rounds:
                return {"action": "give_up", "queue": [], "pending": None,
                        "trace": step(state, "decide", "give_up",
                                      f"still missing {decision.missing} after {rounds} questions")}
            return {"action": "clarify", "queue": queue,
                    "pending": {"action": action, "slots": decision.slots, "missing": decision.missing,
                                "rounds": rounds + 1, "then": queue, "note": decision.note},
                    "trace": step(state, "decide", "clarify", f"'{action}' is missing: {', '.join(decision.missing)}")}

        signature = json.dumps([action, decision.slots, answers], sort_keys=True)
        if signature in state["done"]:
            return {"action": "skip", "queue": queue,
                    "trace": step(state, "decide", "skip", f"'{action}' already ran with the same input")}
        return {"action": action, "queue": queue, "slots": decision.slots, "answers": answers, "attempts": 0,
                "error": None, "pending": None, "done": state["done"] + [signature],
                "trace": step(state, "decide", action, why)}

    def after_decide(self, state: AgentState) -> str:
        action = state["action"]
        if action in TOOL_ACTIONS:
            return "execute_tool"
        if action == "clarify":
            return "ask_clarification"
        if action == "skip":
            return "decide"
        return "respond" if action == "finish" else "reply_directly"

    # ----------------------------------------------- non-tool endpoints
    def ask_clarification(self, state: AgentState) -> dict:
        pending = state["pending"]
        question = clarification_question(pending["action"], pending["missing"], state.get("plan"))
        if pending.get("note"):
            question = f"{pending['note']} {question}"
        return {"reply": state["reply"] + [question], "status": "needs_clarification", "queue": [],
                "trace": step(state, "ask_clarification", "question",
                              "deterministic template; waiting for the student before any tool runs")}

    def reply_directly(self, state: AgentState) -> dict:
        text = {"greeting": "Hello! " + HELP,
                "out_of_scope": "I only help with studying. " + HELP,
                "unclear": "I am not sure what you would like. " + HELP,
                "quiz_hint": state.get("hint", ""),
                "give_up": "I still do not have enough detail, so I dropped that request. " + HELP}[state["action"]]
        status = "needs_clarification" if state["action"] in ("unclear", "quiz_hint") else state["status"]
        return {"reply": state["reply"] + [text], "status": status,
                "trace": step(state, "reply_directly", state["action"], "fixed reply, no tool or LLM call")}

    # -------------------------------------------------------- 4. tools
    def _call(self, state: AgentState, llm: LLMClient, feedback: str) -> dict:
        action, slots = state["action"], state["slots"]
        simplify = state["attempts"] > 0
        if action == "study_plan":
            inp = planner.PlanInput(**{k: v for k, v in slots.items()
                                       if k in planner.PlanInput.model_fields and v not in (None, [])})
            return planner.run(llm, inp, feedback).model_dump()
        if action == "explain_topic":
            inp = explainer.ExplainInput(
                topic=slots["topic"], subject=slots.get("subject"),
                knowledge_level=slots.get("difficulty") or "beginner",
                **({"explanation_style": slots["explanation_style"]} if slots.get("explanation_style") else {}))
            return explainer.run(llm, inp, feedback).model_dump()
        if action == "generate_quiz":
            wanted = slots.get("num_questions") or 5
            inp = quiz_tool.QuizInput(topic=slots["topic"], subject=slots.get("subject"),
                                      difficulty=slots.get("difficulty") or "beginner",
                                      num_questions=min(wanted, 3) if simplify else wanted)  # smaller on retry
            return quiz_tool.run(llm, inp, feedback).model_dump()

        quiz, results = state.get("quiz"), {}
        if state["answers"]:
            for qid, text in state["answers"].items():
                q = next(q for q in quiz["questions"] if str(q["id"]) == qid)
                inp = evaluator.EvalInput(question=q["question"], correct_answer=q["correct_answer"],
                                          student_answer=text, options=q["options"],
                                          reference_explanation=q["explanation"])
                results[qid] = evaluator.run(llm, inp, feedback).model_dump()
        else:
            inp = evaluator.EvalInput(question=slots["question"], student_answer=slots["student_answer"],
                                      correct_answer=slots.get("correct_answer"))
            results["0"] = evaluator.run(llm, inp, feedback).model_dump()
        return {"results": results, "from_quiz": bool(state["answers"])}

    def execute_tool(self, state: AgentState) -> dict:
        action, attempt = state["action"], state["attempts"] + 1
        fault = state.get("fault")
        llm = self.llm
        if fault and fault["target"] == action and attempt <= fault["times"]:
            llm = faulty_llm(fault["mode"])
        try:
            result, error = self._call(state, llm, state.get("error") or ""), None
            reason = f"attempt {attempt} returned a structurally valid result"
        except (LLMError, ToolError) as exc:
            result, error = None, exc.message
            reason = f"attempt {attempt} failed: {exc.message}"
        except ValidationError as exc:
            result, error = None, f"invalid tool input: {exc.errors()[0]['msg']}"
            reason = error
        except Exception as exc:  # a bug in a tool must not crash the conversation
            log.exception("tool %s raised", action)
            result, error = None, f"unexpected tool error ({type(exc).__name__})"
            reason = error
        return {"result": result, "error": error, "attempts": attempt,
                "trace": step(state, "execute_tool", action, reason)}

    def validate_result(self, state: AgentState) -> dict:
        if state["error"]:
            retry = state["attempts"] < self.s.max_tool_attempts
            return {"trace": step(state, "validate_result", "retry" if retry else "recover",
                                  f"attempt {state['attempts']} of {self.s.max_tool_attempts}: {state['error']}")}
        return {"trace": step(state, "validate_result", "accept", "schema and tool-specific checks passed")}

    def after_validation(self, state: AgentState) -> str:
        if not state["error"]:
            return "update_state"
        return "execute_tool" if state["attempts"] < self.s.max_tool_attempts else "recover"

    def recover(self, state: AgentState) -> dict:
        action = state["action"]
        if action == "study_plan":
            slots = {k: v for k, v in state["slots"].items()
                     if k in planner.PlanInput.model_fields and v not in (None, [])}
            plan = planner.fallback(planner.PlanInput(**slots))
            if plan:
                data = plan.model_dump()
                profile = dict(state.get("profile") or {})   # the basic plan is now the current plan
                profile.update(subject=data["subject"], goal=data["goal"], difficulty=data["difficulty"],
                               available_hours=data["total_hours"])
                return {"plan": data, "profile": profile, "current_topic": None, "status": "recovered", "queue": [],
                        "outputs": state["outputs"] + [{"action": action, "data": data}],
                        "reply": state["reply"] + ["The AI planner failed, so here is a basic plan instead.\n\n"
                                                   + render.plan_text(data)],
                        "trace": step(state, "recover", "fallback_plan",
                                      "built a plan without the LLM from the student's own topics")}
        what = {"study_plan": "create the study plan", "explain_topic": "write that explanation",
                "generate_quiz": "create the quiz", "evaluate_answer": "grade that answer"}[action]
        message = (f"Sorry, I could not {what} after {state['attempts']} attempts ({state['error'].rstrip('.')}). "
                   "Your earlier plan, quiz and progress are unchanged. You can try again, "
                   + ("or name topics so I can build a basic plan without the AI." if action == "study_plan"
                      else "or ask me for something else."))
        dropped = f" Remaining steps dropped: {state['queue']}." if state["queue"] else ""
        return {"status": "failed", "queue": [], "reply": state["reply"] + [message],
                "trace": step(state, "recover", "explain_failure", "kept memory intact and told the student." + dropped)}

    # ------------------------------------------------- 5. state update
    def update_state(self, state: AgentState) -> dict:
        action, result, slots = state["action"], state["result"], state["slots"]
        profile = dict(state.get("profile") or {})
        if action == "study_plan":      # the profile describes the latest plan, not a mix of old ones
            for key in ("subject", "goal", "difficulty", "available_hours"):
                profile.pop(key, None)
        for key in ("subject", "goal", "difficulty", "available_hours"):
            if slots.get(key) and (action == "study_plan" or key != "subject" or not profile.get(key)):
                profile[key] = slots[key]
        update: dict = {"profile": profile, "steps": state["steps"] + 1}
        queue, notes, data = list(state["queue"]), "memory updated", result

        if action == "study_plan":
            update["plan"] = result
            update["current_topic"] = None
            text = render.plan_text(result)
        elif action == "explain_topic":
            update["current_topic"] = result["topic"]
            text = render.explanation_text(result)
        elif action == "generate_quiz":
            quiz = {**result, "results": {}}
            update["quiz"], update["current_topic"] = quiz, result["topic"]
            profile["quizzed"] = list(dict.fromkeys(profile.get("quizzed", []) + [result["topic"]]))
            text, data = render.quiz_text(quiz), render.public_quiz(quiz)
            wanted = slots.get("num_questions") or 5
            asked = re.search(r"\b(\d+)\s+(?:\w+\s+)?(?:questions|mcqs?)\b", state["message"], re.I)
            if asked and int(asked.group(1)) > 10:
                text = f"I can ask at most 10 questions at a time.\n\n{text}"
            if len(quiz["questions"]) < wanted:
                text = (f"I could only prepare {len(quiz['questions'])} of the {wanted} questions after a "
                        f"problem, so here is a shorter quiz.\n\n{text}")
        else:
            quiz = state.get("quiz")
            if result["from_quiz"]:
                quiz = {**quiz, "results": {**quiz["results"], **result["results"]}}
                update["quiz"] = quiz
            text = render.evaluation_text(result["results"], quiz if result["from_quiz"] else None)
            # Adapt the workflow to the intermediate result: weak quiz -> revise the topic.
            if result["from_quiz"] and len(quiz["results"]) == len(quiz["questions"]):
                share = sum(r["score"] for r in quiz["results"].values()) / len(quiz["questions"])
                if share < 0.5 and "explain_topic" not in queue:
                    queue.append("explain_topic")
                    wrong = [q["question"] for q in quiz["questions"] if quiz["results"][str(q["id"])]["score"] < 0.8]
                    update["slots"] = Slots(topic=quiz["topic"], difficulty="beginner",
                                            explanation_style="revision that addresses these missed questions: "
                                            + " | ".join(wrong)[:600]).model_dump()
                    text += "\n\nThat was below half, so here is a short revision of the topic."
                    notes = f"quiz score {share:.0%} < 50%, so an explanation step was added"

        return {**update, "queue": queue, "reply": state["reply"] + [text],
                "outputs": state["outputs"] + [{"action": action, "data": data}],
                "trace": step(state, "update_state", action, notes)}

    def after_update(self, state: AgentState) -> str:
        return "decide" if state["queue"] else "respond"

    # ----------------------------------------------------- 6. response
    def respond(self, state: AgentState) -> dict:
        reply = "\n\n---\n\n".join(state["reply"]) or HELP
        history = (state.get("history") or []) + [{"role": "student", "content": state["message"][:500]},
                                                  {"role": "assistant", "content": reply[:500]}]
        limit = self.s.max_history_messages
        return {"history": history[-limit:] if limit else [], "reply": [reply], "fault": None,
                "trace": step(state, "respond", state["status"], "turn complete")}
