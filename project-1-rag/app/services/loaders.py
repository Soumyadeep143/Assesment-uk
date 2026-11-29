"""File validation and text extraction for PDF (PyMuPDF) and TXT."""
from dataclasses import dataclass
from pathlib import PurePath

import pymupdf

from ..errors import FileTooLarge, UnreadableDocument, UnsupportedFileType

ALLOWED = {".pdf", ".txt"}


@dataclass
class Page:
    number: int
    text: str


def safe_name(filename: str) -> str:
    """Drop any client-supplied directory part (path traversal defence)."""
    return PurePath((filename or "").replace("\\", "/")).name.strip()


def validate_file(filename: str, data: bytes, max_mb: float) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise UnsupportedFileType(f"'{filename}': only .pdf and .txt files are accepted.")
    if len(data) > max_mb * 1024 * 1024:
        raise FileTooLarge(f"'{filename}' is larger than the {max_mb:g} MB limit.")
    if not data:
        raise UnreadableDocument(f"'{filename}' is empty.")
    # Content check: the extension alone is not trustworthy.
    if suffix == ".pdf" and b"%PDF-" not in data[:1024]:
        raise UnreadableDocument(f"'{filename}' is not a valid PDF (missing PDF header).")
    if suffix == ".txt" and b"\x00" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise UnreadableDocument(f"'{filename}' looks like a binary file, not text.")
    return suffix


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _extract_pdf(filename: str, data: bytes, max_pages: int) -> list[Page]:
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise UnreadableDocument(f"'{filename}' is password protected.")
            if doc.page_count > max_pages:
                raise FileTooLarge(f"'{filename}' has more than {max_pages} pages.")
            return [Page(i + 1, page.get_text("text", sort=True)) for i, page in enumerate(doc)]
    except (UnreadableDocument, FileTooLarge):
        raise
    except Exception as exc:  # PyMuPDF raises several unrelated types for corrupt input
        raise UnreadableDocument(f"'{filename}' could not be parsed; the PDF appears corrupted.") from exc


def extract(filename: str, data: bytes, max_mb: float, max_pages: int) -> list[Page]:
    suffix = validate_file(filename, data, max_mb)
    pages = _extract_pdf(filename, data, max_pages) if suffix == ".pdf" else [Page(1, _decode_text(data))]
    if not any(p.text.strip() for p in pages):
        hint = " It may be a scanned PDF; OCR is not supported." if suffix == ".pdf" else ""
        raise UnreadableDocument(f"'{filename}' contains no extractable text.{hint}")
    return pages
