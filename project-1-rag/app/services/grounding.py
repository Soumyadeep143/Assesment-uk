"""Deterministic checks applied to every generated answer, plus a numeric conflict detector.

These checks catch invented quotes, citations to sources that were not supplied, and numbers that
are not in the cited text. They do NOT prove that an answer is true or that it follows logically.
"""
import re
import unicodedata

from .vector_store import tokenize


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                                         "–": "-", "—": "-"}))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
        "sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
WORD_VALUES = {w: i for i, w in enumerate(UNITS)} | {w: 20 + 10 * i for i, w in enumerate(TENS)}
NUMBER_WORD = (rf"(?:(?:{'|'.join(TENS)})(?:[- ](?:{'|'.join(UNITS[1:10])}))?|"
               rf"{'|'.join(sorted(UNITS, key=len, reverse=True))})")
# Words after which a spelled-out number is a factual quantity ("two hours"), not prose ("one of the two").
MEASURES = r"(?:(?:calendar|working|business) )?(?:second|minute|hour|day|week|month|year|percent|per cent|kilogram|" \
           r"kg|metre|meter|km|rupee|dollar|time)s?"


def word_value(words: str) -> str:
    return str(sum(WORD_VALUES[w] for w in re.split(r"[- ]", words.lower())))


def stated_numbers(text: str) -> set[str]:
    """Quantities an answer asserts: digits, and spelled-out numbers followed by a unit."""
    spelled = re.findall(rf"\b({NUMBER_WORD})[- ]{MEASURES}\b", text, re.I)
    return numbers(text) | {word_value(w) for w in spelled}


def supported_numbers(text: str) -> set[str]:
    """Every number present in a source or question, whether written as digits or words."""
    return numbers(text) | {word_value(w) for w in re.findall(rf"\b({NUMBER_WORD})\b", text, re.I)}


CITATION = re.compile(r"\[\s*\d+(?:\s*[,;]\s*\d+)*\s*\]")      # [1] or [1, 2]


def check_answer(answer: str, citations: list[int], quotes: list[tuple[int, str]],
                 sources: list[str], question: str) -> tuple[list[int], list[str]]:
    """Return (valid citation numbers, problems). `sources[i]` is the text of source number i+1."""
    problems = []
    if not answer.strip():
        problems.append("the answer is empty")
    inline = {int(n) for group in CITATION.findall(answer) for n in re.findall(r"\d+", group)}
    cited = sorted(set(citations) | inline)
    invalid = [c for c in cited if not 1 <= c <= len(sources)]
    if invalid:
        problems.append(f"cites sources that do not exist: {invalid}")
    valid = [c for c in cited if 1 <= c <= len(sources)]
    if not valid:
        problems.append("has no citation")

    verified, fabricated = set(), set()
    for n, quote in quotes:
        text = normalise(quote)
        if not (1 <= n <= len(sources) and text and text in normalise(sources[n - 1])):
            fabricated.add(n)
        elif len(text) >= 6:          # a very short fragment is too weak to count as support
            verified.add(n)
    if fabricated:
        problems.append(f"includes a quote that was not found in the source it names: {sorted(fabricated)}")
    unquoted = [n for n in valid if n not in verified]
    if unquoted or not verified:
        problems.append(f"has no supporting quote copied from cited source(s) {unquoted or 'at all'}")
    valid = sorted(set(valid) | verified)

    body = CITATION.sub(" ", answer)
    body = re.sub(r"(?m)^\s*\d+[.)]\s", " ", body)          # list numbering
    available = supported_numbers(" ".join(sources[c - 1] for c in valid)) | supported_numbers(question)
    unsupported = stated_numbers(body) - available
    if unsupported:
        problems.append(f"contains numbers that are not in the cited sources: {sorted(unsupported)}")
    return valid, problems


def find_conflicts(passages: list[tuple[str, str]], threshold: float = 0.6) -> list[str]:
    """Heuristic: two similar sentences from different files stating different numbers.
    passages = [(filename, text)]. Catches changed figures, not differences worded in other ways."""
    sentences = []
    for filename, text in passages:
        for s in re.split(r"(?<=[.!?])\s+|\n+", text):
            found, words = numbers(s), {w for w in tokenize(s) if not w.isdigit()}
            if found and len(words) >= 3:
                sentences.append((filename, s.strip(), words, found))
    notes = []
    for i, (f1, s1, w1, n1) in enumerate(sentences):
        for f2, s2, w2, n2 in sentences[i + 1:]:
            if f1 != f2 and n1 != n2 and len(w1 & w2) / len(w1 | w2) >= threshold:
                note = f'{f1} says "{s1}" but {f2} says "{s2}"'
                if note not in notes:
                    notes.append(note)
    return notes[:3]
