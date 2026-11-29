"""Decision policy: pure Python. Fills slots from memory and decides whether to act or to ask."""
import re
from dataclasses import dataclass, field

from ..state.schemas import Slots
from .classifier import missing_topic_reference, resolve_topic


@dataclass
class Decision:
    slots: dict
    missing: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    note: str = ""      # told to the student before the question


GENERIC = {"basics", "the basics", "basic", "fundamentals", "the fundamentals", "introduction", "intro",
           "everything", "all topics"}


# Wording that says the student is changing the plan they already have.
CONTINUES = re.compile(r"\b(update|change|adjust|revise|redo|rework|modify|extend|shorten|continue|same|previous|"
                       r"current|existing)\b", re.I)


def continues_plan(subject: str | None, previous: str | None, message: str) -> bool:
    named = (subject or "").strip().lower()
    if named and previous and named != previous.lower():
        return False                                   # a different subject is always a new plan
    return bool(CONTINUES.search(message)) or bool(named and named in message.lower())


NUMBER_WORDS = re.compile(
    r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|half|couple|"
    r"dozen|an hour)\b", re.I)


def _stated(value: str, message: str) -> bool:
    """Is this text something the student typed? Whole phrase, one of its words, or its initials."""
    value, text = value.lower().strip(), message.lower()
    words = re.findall(r"[a-z0-9+#]+", value)
    typed = set(re.findall(r"[a-z0-9+#]+", text))
    initials = "".join(w[0] for w in words)
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(value)}(?![a-z0-9])", text)
                or any(len(w) > 1 and w in typed for w in words)
                or (len(words) > 1 and initials in typed))


HOURS = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(?:hours?|hrs?|ghante)\b", re.I)
CLAIM = re.compile(r"^\s*is (?:it|this) (?:correct|right|true) that (.+?)[\s?.]*$", re.I | re.S)


def impossible_hours(message: str) -> bool:
    return any(not 0.25 <= float(v) <= 2000 for v in HOURS.findall(message))


def ground(slots: dict, message: str) -> dict:
    """Drop study-plan details that the model did not get from this message (for example, copied from
    earlier turns). Anything dropped is later asked for, or inherited by the rules in `prepare`."""
    s = dict(slots)
    for key in ("subject", "topic"):
        if s.get(key) and not _stated(s[key], message):
            del s[key]
    if s.get("topics"):
        s["topics"] = [t for t in s["topics"] if _stated(t, message)]
    if s.get("available_hours") is not None and not NUMBER_WORDS.search(message):
        del s["available_hours"]
    return s


def tidy_topics(slots: dict, message: str) -> dict:
    """"ai/ml" is one subject, not a list of topics the plan must consist of."""
    s = dict(slots)
    topics = [t.strip() for t in s.get("topics") or [] if t.strip()]
    joined = next((token for token in re.findall(r"[A-Za-z0-9+#]+(?:/[A-Za-z0-9+#]+)+", message)
                   if topics and all(t.lower() in token.lower().split("/") for t in topics)), None)
    if joined:
        s["subject"], topics = joined, []
    elif s.get("subject"):
        subject = s["subject"].lower().strip()
        parts = {subject, *re.split(r"\s*(?:/|,|&|and)\s*", subject)}
        if all(t.lower() in parts for t in topics) and (len(topics) < 2 or "/" in subject):
            topics = []
    s["topics"] = topics
    return s


def merge(old: dict, new: dict) -> dict:
    return {**old, **{k: v for k, v in new.items() if v not in (None, "", [])}}


def answer_to(question: dict, extracted: str | None, message: str) -> str | None:
    """The student's answer to a quiz question, or None if the message does not contain one."""
    if question["type"] == "mcq":
        options = {o.strip().lower().rstrip(".") for o in question["options"]}
        for text in (extracted, message):
            value = (text or "").strip().rstrip(".")
            if re.fullmatch(r"\(?[A-Da-d]\)?", value) or value.lower() in options:
                return value
        return None
    if extracted:
        return extracted
    return None if message.strip().endswith("?") else message


def prepare(action: str, slots: dict, memory: dict, message: str, answers: dict, force_defaults: bool,
            asked_before: bool = False) -> Decision:
    """Return the completed slots, what is still missing, and why values were chosen."""
    s = merge(Slots().model_dump(), slots)
    profile, plan = memory.get("profile") or {}, memory.get("plan")
    d = Decision(slots=s)
    # "Python basics" describes depth; it must not become the only topic of a plan.
    s["topics"] = [t for t in s.get("topics") or [] if t.strip().lower() not in GENERIC]
    if (s.get("topic") or "").strip().lower() in GENERIC:
        s["topic"] = None

    def inherit(key: str, value, why: str):
        if s.get(key) in (None, "", []) and value not in (None, "", []):
            s[key] = value
            d.reasons.append(why)

    teaching = action in ("explain_topic", "generate_quiz")
    absent = missing_topic_reference(message, plan) if teaching else None
    if absent:
        s["topic"], s["topics"] = None, []
        d.missing.append("topic")
        d.note = (f"Your plan has no '{absent}'." if plan
                  else f"There is no study plan yet, so I cannot find '{absent}'.")
        d.reasons.append("the message refers to a topic that does not exist")

    elif teaching:
        quizzed = memory.get("quizzed") or []
        topic, why = resolve_topic(message, plan, memory.get("current_topic"), quizzed)
        inherit("topic", topic, why)
        inherit("topic", (s.get("topics") or [None])[0], "used the topic the student listed")
        if not s.get("topic") and memory.get("current_topic") and action == "generate_quiz":
            inherit("topic", memory["current_topic"], "used the topic under discussion")
        inherit("topic", s.get("subject"), "used the subject as the topic")
        inherit("subject", profile.get("subject"), "subject remembered from earlier")
        inherit("difficulty", profile.get("difficulty"), "difficulty remembered from earlier")
        if not s.get("topic"):
            d.missing.append("topic")

    elif action == "study_plan" and impossible_hours(message):
        s["available_hours"] = None
        inherit("subject", s.get("topic"), "used the topic as the subject")
        d.note = "Study time has to be between 0.25 and 2000 hours."
        d.reasons.append("the stated study time is outside the allowed range")
        d.missing += (["subject"] if not s.get("subject") else []) + ["available_hours"]

    elif action == "study_plan":
        inherit("subject", s.get("topic"), "used the topic as the subject")
        previous = profile.get("subject")
        if plan:
            # Details of an existing plan carry over only when the student is continuing it. A pending
            # question means this was already judged to be a new plan.
            if asked_before or not continues_plan(s.get("subject"), previous, message):
                profile = {}
                d.reasons.append("treated as a new plan, so nothing was copied from the previous one")
        elif s.get("subject") and previous and s["subject"].lower() != previous.lower():
            profile = {}
        inherit("subject", profile.get("subject"), "subject remembered from earlier")
        inherit("subject", ", ".join(s.get("topics") or []) or None, "named the subject after the listed topics")
        inherit("available_hours", profile.get("available_hours"), "study time remembered from earlier")
        inherit("difficulty", profile.get("difficulty"), "difficulty remembered from earlier")
        inherit("goal", profile.get("goal"), "goal remembered from earlier")
        if force_defaults:
            inherit("available_hours", 10, "asked twice already, so assumed 10 hours")
        if not s.get("subject"):
            d.missing.append("subject")
        if not s.get("available_hours"):
            d.missing.append("available_hours")

    elif action == "evaluate_answer" and not answers and (claim := CLAIM.match(message)):
        s["question"] = f"Is this statement true: {claim.group(1)}?"
        s["student_answer"], s["correct_answer"] = "Yes, it is true.", None
        d.reasons.append("the student asked whether a statement is true, so the statement is checked")

    elif action == "evaluate_answer" and not answers:
        quiz = memory.get("quiz")
        open_q = next((q for q in quiz["questions"] if str(q["id"]) not in quiz["results"]), None) if quiz else None
        if open_q and not s.get("question"):
            # A reply to the active quiz: grade it only if it really is an answer. Grades are permanent.
            reply = answer_to(open_q, s.get("student_answer"), message)
            if reply:
                answers[str(open_q["id"])] = reply
                d.reasons.append(f"treated the message as the answer to quiz question {open_q['id']}")
            else:
                d.missing.append("student_answer")
                d.reasons.append("no answer to the open question was found, so nothing was graded")
        else:
            if not s.get("question"):
                d.missing.append("question")
            if not s.get("student_answer"):
                d.missing.append("student_answer")
    return d


QUESTIONS = {
    "topic": "which topic you mean",
    "subject": "which subject or skill you want to study",
    "available_hours": "how many hours you have in total",
    "question": "the question you are answering",
    "student_answer": "your answer",
}


def clarification_question(action: str, missing: list[str], plan: dict | None) -> str:
    asks = [QUESTIONS[m] for m in missing]
    what = " and ".join(asks)
    purpose = {"study_plan": "build your study plan", "explain_topic": "explain it", "generate_quiz": "make the quiz",
               "evaluate_answer": "check your answer"}[action]
    hint = ""
    if "topic" in missing and plan:
        hint = " Your plan has: " + ", ".join(f"{s['order']}) {s['topic']}" for s in plan["sessions"]) + "."
    return f"To {purpose}, please tell me {what}.{hint}"
