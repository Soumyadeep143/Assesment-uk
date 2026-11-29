"""Turn validated tool results into student-facing text, and hide quiz answers until attempted."""
import re

LETTERS = "ABCD"
CODE_LINE = re.compile(r"^\s*(for .+ in .+:|while .+:|if .+:|def \w+\(.*|class \w+.*:|import \w+.*|"
                       r"from \w+ import .+|print\(.*|[A-Za-z_]\w*\s*=\s*.+|SELECT\b.+)$")


def block(text: str) -> str:
    """Model text that may carry code. The first line stays prose; further lines are shown as code,
    otherwise Markdown joins them and breaks the layout around them."""
    first, _, rest = text.strip().partition("\n")
    if rest.strip() and "```" not in text and CODE_LINE.match(first):
        return f"```\n{text.strip()}\n```"                # code from the very first line
    if not rest.strip() or "```" in text:
        return text.strip()
    code = rest.strip("\n")
    return f"{first}\n\n```\n{code}\n```"


def item(text: str) -> str:
    return "- " + block(text).replace("\n", "\n  ")


def plan_text(plan: dict) -> str:
    lines = [f"**Study plan: {plan['subject']}** ({plan['total_hours']:g} h, {plan['difficulty']})",
             "", f"Goal: {plan['goal']}", ""]
    for s in plan["sessions"]:
        lines.append(f"{s['order']}. **{s['topic']}** – {s['hours']:g} h")
        lines += [f"   - {o}" for o in s["objectives"]]
    for n in plan["notes"]:
        lines += ["", f"_{n}_"]
    return "\n".join(lines)


def explanation_text(e: dict) -> str:
    return "\n".join([f"**{e['topic']}**", "", e["explanation"], "", "**Examples**",
                      "", *[item(x) for x in e["examples"]], "", "**Key concepts**: " + ", ".join(e["key_concepts"]),
                      "", f"**Summary**: {e['summary']}"])


def quiz_text(quiz: dict) -> str:
    lines = [f"**Quiz: {quiz['topic']}** ({quiz['difficulty']})", ""]
    for q in quiz["questions"]:
        # No Markdown numbered list here: code inside a question would break it.
        lines += [f"**Q{q['id']}.** {block(q['question'])}", ""]
        if q["options"]:
            lines += [item(f"{LETTERS[i]}) {o}") for i, o in enumerate(q["options"])] + [""]
    example = " ".join(f"{q['id']}{'BCA'[i % 3]}" for i, q in enumerate(quiz["questions"][:3]))
    lines += [f"Reply with your answers, for example `{example}`."]
    return "\n".join(lines)


def public_quiz(quiz: dict) -> dict:
    """The quiz without correct answers and explanations."""
    hidden = ("correct_answer", "explanation")
    return {**quiz, "questions": [{k: v for k, v in q.items() if k not in hidden} for q in quiz["questions"]]}


def evaluation_text(results: dict, quiz: dict | None) -> str:
    lines = []
    for qid, r in results.items():
        label = f"Q{qid}" if qid != "0" else "Your answer"
        chose = r.get("method") == "deterministic" and qid != "0"
        answered = f" You answered {r['student_answer']}." if chose else ""
        lines += [f"**{label}: {r['verdict']}** (score {r['score']:g}).{answered} {r['explanation']}", ""]
        areas = [a for a in r["areas_for_improvement"] if not a.startswith("Review: ")]   # repeats the question
        if areas:
            lines += [f"- Improve: {a}" for a in areas] + [""]
    if quiz:
        done, total = len(quiz["results"]), len(quiz["questions"])
        score = sum(r["score"] for r in quiz["results"].values())
        lines.append(f"Score so far: {score:g}/{done}" if done < total else f"**Final score: {score:g}/{total}**")
    return "\n".join(lines)
