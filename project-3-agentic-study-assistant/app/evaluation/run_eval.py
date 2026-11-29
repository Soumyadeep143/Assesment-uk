"""Evaluation harness. All numbers and transcripts are produced by the run.

  python -m app.evaluation.run_eval decisions --classifier rules   # fallback classifier, no LLM
  python -m app.evaluation.run_eval decisions --classifier llm     # needs a configured LLM
  python -m app.evaluation.run_eval scenarios                      # the three scenarios, live LLM
  python -m app.evaluation.run_eval scenarios --simulated          # same, with the test double
  python -m app.evaluation.run_eval unseen                         # cases never used for tuning, live LLM
"""
import argparse
import json
import time
from datetime import datetime, timezone

from ..agents.classifier import classify_with_llm, keyword_classify
from ..config import ROOT, Settings
from ..errors import LLMError
from ..services.assistant import StudyAssistant
from ..services.llm import LLMClient, build_llm

REPORTS = ROOT / "reports"
CASES = json.loads((ROOT / "app" / "evaluation" / "decision_cases.json").read_text(encoding="utf-8"))

SCENARIOS = [
    ("Scenario 1 - multi-step learning", [
        ("Make me a study plan to learn Python basics. I'm a beginner and have 10 hours.", None),
        ("Now quiz me on one of the topics, 3 questions please.", None),
        ("1A 2B 3C", None),
    ]),
    ("Scenario 2 - ambiguous request", [
        ("I need help preparing.", None),
        ("It's for my statistics exam.", None),
        ("About 8 hours.", None),
    ]),
    ("Scenario 3 - failures and recovery", [
        ("Quiz me on Python dictionaries, 5 questions.",
         {"target": "generate_quiz", "mode": "invalid_output", "times": 1}),
        ("Make a study plan for SQL covering joins and indexes, 4 hours.",
         {"target": "study_plan", "mode": "provider_error", "times": 2}),
        ("Explain database normalisation.", {"target": "explain_topic", "mode": "wrong_shape", "times": 2}),
        ("Explain database normalisation.", None),
    ]),
]


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_decisions(kind: str, delay: float) -> None:
    settings = Settings()
    llm = build_llm(settings)
    if kind == "llm" and not llm.configured:
        raise SystemExit(f"Cannot evaluate the LLM classifier: {llm.not_configured_reason}")
    rows = []
    for case in CASES:
        try:
            result = classify_with_llm(llm, case["message"], {}) if kind == "llm" else keyword_classify(case["message"])
            got = result.actions
        except LLMError as exc:
            got = [f"ERROR: {exc.message}"]
        rows.append({**case, "got": got, "exact": got == case["expected"],
                     "first_action_right": got[:1] == case["expected"][:1]})
        if kind == "llm":
            time.sleep(delay)
    n = len(rows)
    summary = {"cases": n, "exact_sequence": f"{sum(r['exact'] for r in rows)}/{n}",
               "first_action": f"{sum(r['first_action_right'] for r in rows)}/{n}"}
    print(json.dumps(summary))
    for r in rows:
        if not r["exact"]:
            print("  miss:", r["message"], "expected", r["expected"], "got", r["got"])
    REPORTS.mkdir(exist_ok=True)
    name = f"decisions_{kind}.json"
    model = f"{settings.llm_provider}:{settings.llm_model}" if kind == "llm" else "keyword rules"
    (REPORTS / name).write_text(json.dumps({"run_at": stamp(), "classifier": model, "summary": summary,
                                            "cases": rows}, indent=2), encoding="utf-8")
    print("saved", REPORTS / name)


def run_scenarios(simulated: bool, delay: float) -> None:
    settings = Settings(enable_fault_injection=True)
    if simulated:
        from tests.conftest import FakeTutor, intent  # test double, only for a keyless dry run
        tutor = FakeTutor()
        tutor.intents = [
            intent("study_plan", subject="Python", difficulty="beginner", available_hours=10),
            intent("generate_quiz", num_questions=3),
            intent("study_plan"), intent("unclear", subject="Statistics"), intent("study_plan", available_hours=8),
            intent("generate_quiz", topic="Python dictionaries", num_questions=5),
            intent("study_plan", subject="SQL", topics=["Functions", "Loops"], available_hours=4),
            intent("explain_topic", topic="database normalisation"),
            intent("explain_topic", topic="database normalisation"),
        ]
        llm, model = LLMClient(tutor, max_retries=1), "SIMULATED test double (not a real model)"
    else:
        llm, model = build_llm(settings), f"{settings.llm_provider}:{settings.llm_model}"
        if not llm.configured:
            raise SystemExit(f"Cannot run live scenarios: {llm.not_configured_reason}")

    agent = StudyAssistant(llm, settings)
    out = ["# Scenario transcripts", "", f"Run at {stamp()} · model: **{model}**",
           "Failures in scenario 3 are injected on purpose; everything reacting to them is the real code.", ""]
    if simulated:
        out += ["> These transcripts show the workflow's decisions only. The content comes from a test double.", ""]
    for number, (title, turns) in enumerate(SCENARIOS, 1):
        out += [f"## {title}", ""]
        for message, fault in turns:
            started = time.perf_counter()
            result = agent.chat(f"scenario-{number}", message, fault)
            elapsed = time.perf_counter() - started
            out += [f"### Student: {message}"]
            if fault:
                out += [f"*Injected failure: {fault['mode']} on {fault['target']}, {fault['times']} attempt(s)*"]
            out += ["", f"Status: `{result['status']}` · {elapsed:.1f}s", "",
                    "| # | Node | Decision | Why |", "|---|---|---|---|"]
            out += [f"| {i} | {t['node']} | {t['decision']} | {t['reason'].replace('|', '/').strip()} |"
                    for i, t in enumerate(result["trace"], 1)]
            out += ["", "<details><summary>Reply</summary>", "", result["reply"], "", "</details>", ""]
            print(title.split(" - ")[0], "|", message[:50], "->", result["status"],
                  [o["action"] for o in result["outputs"]])
            if not simulated:
                time.sleep(delay)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / ("scenarios_simulated.md" if simulated else "scenarios_live.md")
    path.write_text("\n".join(out), encoding="utf-8")
    print("saved", path)


def run_unseen(delay: float) -> None:
    """Whole-conversation cases that were never used to tune the prompt or the policy."""
    settings = Settings(enable_fault_injection=True)
    llm = build_llm(settings)
    if not llm.configured:
        raise SystemExit(f"Cannot run: {llm.not_configured_reason}")
    cases = json.loads((ROOT / "app" / "evaluation" / "unseen_cases.json").read_text(encoding="utf-8"))["cases"]
    agent = StudyAssistant(llm, settings)
    rows = []
    for case in cases:
        turns = [("x" * (settings.max_message_chars + 1)) if t == "@@LONG@@" else t for t in case["turns"]]
        for number, message in enumerate(turns, 1):
            fault = case.get("fault") if number == len(turns) else None
            started = time.perf_counter()
            result = agent.chat(case["id"], message, fault)
            seconds = time.perf_counter() - started
            if result["status"] != "rejected":
                time.sleep(delay)
        actions = [t["decision"] for t in result["trace"] if t["node"] == "decide" and t["decision"] != "finish"]
        want = case["expect"]
        status_ok = result["status"] == want["status"]
        actions_ok = (len(actions) == len(want["actions"])
                      and all(a in w.split("|") for a, w in zip(actions, want["actions"])))
        # An LLM outage during a case says nothing about the decision, so it is reported separately.
        outage = not case.get("fault") and any("unavailable after" in t["reason"] for t in result["trace"])
        rows.append({"id": case["id"], "category": case["category"], "turns": case["turns"], "expected": want,
                     "status": result["status"], "actions": actions, "status_ok": status_ok,
                     "actions_ok": actions_ok, "passed": status_ok and actions_ok, "llm_outage": outage,
                     "seconds": round(seconds, 2), "reply": result["reply"][:600], "trace": result["trace"]})
        print(case["id"], case["category"], "PASS" if rows[-1]["passed"] else
              f"FAIL status={result['status']} actions={actions}", "(llm outage)" if outage else "")
    by_category = {}
    for row in rows:
        c = by_category.setdefault(row["category"], [0, 0])
        c[0] += row["passed"]
        c[1] += 1
    summary = {"passed": f"{sum(r['passed'] for r in rows)}/{len(rows)}",
               "llm_outages": sum(r["llm_outage"] for r in rows),
               "by_category": {k: f"{a}/{b}" for k, (a, b) in by_category.items()}}
    print(json.dumps(summary))
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / "unseen_eval.json"
    path.write_text(json.dumps({"run_at": stamp(), "model": f"{settings.llm_provider}:{settings.llm_model}",
                                "summary": summary, "cases": rows}, indent=2), encoding="utf-8")
    print("saved", path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["decisions", "scenarios", "unseen"])
    parser.add_argument("--classifier", choices=["rules", "llm"], default="rules")
    parser.add_argument("--simulated", action="store_true")
    parser.add_argument("--delay", type=float, default=4.0)
    args = parser.parse_args()
    if args.command == "decisions":
        run_decisions(args.classifier, args.delay)
    elif args.command == "unseen":
        run_unseen(args.delay)
    else:
        run_scenarios(args.simulated, args.delay)


if __name__ == "__main__":
    main()
