"""Text cleaning and structure-aware chunking.

Pages are cleaned, split into sections at headings, then each section is split recursively
(paragraph -> line -> sentence -> word). Chunks never cross a page or section boundary, so
every chunk can be cited precisely. The heading is prepended to the text that gets embedded.
"""
import re
import unicodedata

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .loaders import Page

HEADING = re.compile(r"^(#{1,6}\s+.+|\d+(\.\d+)*[.)]?\s+[A-Z][^.?!:]{2,70}|[A-Z][A-Z0-9 &/\-]{3,60})$")


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f­​﻿]", "", text)
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)      # re-join words hyphenated at a line break
    text = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n"))
    text = re.sub(r"(?m)^(page \d+( of \d+)?|\d{1,4})$\n?", "", text, flags=re.IGNORECASE)  # page numbers
    return re.sub(r"\n{3,}", "\n\n", text).strip()


NUMBERED = re.compile(r"^\d+(\.\d+)*[.)]\s+")


def _is_list_item(lines: list[str], i: int) -> bool:
    """A numbered line next to another numbered line is a list item, not a heading."""
    if not NUMBERED.match(lines[i]):
        return False
    before = next((x for x in reversed(lines[:i]) if x), "")
    after = next((x for x in lines[i + 1:] if x), "")
    return bool(NUMBERED.match(before) or NUMBERED.match(after))


def split_sections(text: str, current: str = "") -> list[tuple[str, str]]:
    """Return (heading, body) pairs; `current` carries a heading over from the previous page.
    No line is ever discarded: a heading with nothing under it is kept as text of the next section."""
    lines = text.split("\n")
    sections, heading, body, orphans, unused = [], current, [], [], False

    def close() -> bool:
        if not "".join(body).strip():
            return False
        sections.append((heading, "\n".join(orphans + body).strip()))
        orphans.clear()
        return True

    for i, line in enumerate(lines):
        if HEADING.match(line) and not _is_list_item(lines, i):
            if not close() and unused:
                orphans.append(heading)
            heading, body, unused = line.lstrip("# ").strip(), [], True
        else:
            body.append(line)
            unused = unused and not line.strip()
    if not close():
        rest = orphans + ([heading] if unused else [])
        if rest:
            sections.append((heading, "\n".join(rest)))
    return sections


def chunk_pages(pages: list[Page], chunk_size: int, chunk_overlap: int) -> list[dict]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", r"(?<=[.!?]) ", " ", ""], is_separator_regex=True, keep_separator=True)
    chunks, heading = [], ""
    for page in pages:
        for heading, body in split_sections(clean_text(page.text), heading):
            for piece in splitter.split_text(body):
                piece = piece.strip()
                if len(piece) >= 3:
                    chunks.append({"page": page.number, "section": heading, "text": piece})
    return chunks
