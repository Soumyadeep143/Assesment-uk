import pymupdf
import pytest

from app.errors import (DuplicateDocument, FileTooLarge, UnreadableDocument, UnsupportedFileType)
from app.services import chunking, loaders
from app.services.loaders import Page

POLICY = b"LEAVE POLICY\n\nAnnual leave\nEmployees receive 24 days of paid annual leave per year.\n"


def make_pdf(*pages, **save):
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    return doc.tobytes(**save)


def test_pdf_text_and_page_numbers_are_extracted():
    pages = loaders.extract("a.pdf", make_pdf("first page text", "second page text"), 10, 50)
    assert [(p.number, p.text.strip()) for p in pages] == [(1, "first page text"), (2, "second page text")]


@pytest.mark.parametrize("name,data,error", [
    ("a.docx", b"hello", UnsupportedFileType),
    ("a.txt", b"", UnreadableDocument),
    ("a.txt", b"\x00\x01\x02binary", UnreadableDocument),
    ("a.pdf", b"not a pdf at all", UnreadableDocument),
    ("a.pdf", b"%PDF-1.7\ngarbage garbage", UnreadableDocument),
    ("a.txt", b"   \n\n  ", UnreadableDocument),
])
def test_bad_files_are_rejected(name, data, error):
    with pytest.raises(error):
        loaders.extract(name, data, 10, 50)


def test_pdf_without_text_mentions_ocr():
    with pytest.raises(UnreadableDocument, match="OCR"):
        loaders.extract("scan.pdf", make_pdf(""), 10, 50)


def test_password_protected_pdf_is_rejected():
    data = make_pdf("secret", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(UnreadableDocument, match="password"):
        loaders.extract("locked.pdf", data, 10, 50)


def test_size_and_page_limits():
    with pytest.raises(FileTooLarge):
        loaders.extract("big.txt", b"a" * 2048, 0.001, 50)
    with pytest.raises(FileTooLarge):
        loaders.extract("long.pdf", make_pdf("a", "b", "c"), 10, 2)


def test_client_paths_are_stripped():
    assert loaders.safe_name("../../etc/passwd.txt") == "passwd.txt"
    assert loaders.safe_name("C:\\temp\\x.pdf") == "x.pdf"


def test_non_utf8_text_is_decoded():
    assert "café" in loaders.extract("a.txt", "café menu".encode("cp1252"), 10, 5)[0].text


def test_cleaning_joins_hyphenation_and_drops_page_numbers():
    out = chunking.clean_text("infor-\nmation   here\nPage 3 of 9\n\n\n\nnext\u00ad")
    assert out == "information here\n\nnext"


def test_chunks_respect_size_overlap_and_sections():
    body = " ".join(f"Sentence number {i} talks about leave rules." for i in range(60))
    chunks = chunking.chunk_pages([Page(1, f"1. Leave Rules\n{body}")], 300, 80)
    assert len(chunks) > 3
    assert all(len(c["text"]) <= 300 and c["section"] == "1. Leave Rules" for c in chunks)
    overlap_found = any(a["text"][-30:] in b["text"] for a, b in zip(chunks, chunks[1:]))
    assert overlap_found


def test_heading_carries_over_to_next_page():
    chunks = chunking.chunk_pages([Page(1, "WARRANTY TERMS\nParts are covered."),
                                   Page(2, "Labour is also covered.")], 500, 50)
    assert [c["section"] for c in chunks] == ["WARRANTY TERMS", "WARRANTY TERMS"]


def test_ingest_tracks_metadata(make_service):
    info = make_service().ingest("leave.txt", POLICY)
    assert info.filename == "leave.txt" and info.chunk_count >= 1 and info.pages == 1 and len(info.doc_id) == 12


def test_same_content_or_same_name_is_rejected(make_service):
    service = make_service()
    service.ingest("leave.txt", POLICY)
    with pytest.raises(DuplicateDocument):
        service.ingest("copy.txt", POLICY)
    with pytest.raises(DuplicateDocument):
        service.ingest("leave.txt", POLICY + b"changed")


def test_duplicate_chunks_are_stored_once_and_keep_both_sources(make_service):
    service = make_service()
    service.ingest("a.txt", POLICY)
    info = service.ingest("b.txt", POLICY.replace(b"24 days of", b"24  days of") + b"\n")
    assert info.duplicate_chunks == info.chunk_count
    assert len(service.store.chunks) == info.chunk_count
    assert {s["filename"] for s in service.store.chunks[0]["sources"]} == {"a.txt", "b.txt"}
    # metadata filter on the second document still finds the shared chunk
    assert service.store.dense("annual leave", {info.doc_id})


def test_delete_keeps_chunks_shared_with_other_documents(make_service):
    service = make_service()
    first = service.ingest("a.txt", POLICY)
    service.ingest("b.txt", POLICY + b"\n")
    service.delete(first.doc_id)
    assert [s["filename"] for s in service.store.chunks[0]["sources"]] == ["b.txt"]


def test_index_survives_restart(make_service):
    first = make_service(persist_index=True)
    first.ingest("leave.txt", POLICY)
    second = make_service(persist_index=True)
    assert [d.filename for d in second.list_documents()] == ["leave.txt"]
    assert second.retrieve("annual leave days").context


@pytest.mark.parametrize("text", [
    "Setup guide\nFollow these steps\n1. Install the agent on the host\n2. Register the host\n3. Reboot the host\nDone.",
    "1. Install the agent\n\n2. Register the host\n\n3. Reboot the host",
    "ANNUAL REPORT\nSUMMARY OF RESULTS\nRevenue grew.\nAPPENDIX",
    "# Title\n## Subtitle\n### Detail",
])
def test_chunking_never_discards_a_line(text):
    chunks = chunking.chunk_pages([Page(1, text)], 900, 150)
    kept = "\n".join(c["section"] + "\n" + c["text"] for c in chunks)
    for line in filter(None, (x.lstrip("# ").strip() for x in text.split("\n"))):
        assert line in kept, line


def test_numbered_list_items_are_not_headings():
    chunks = chunking.chunk_pages([Page(1, "SETUP\n1. Install the agent\n2. Register the host")], 900, 150)
    assert [c["section"] for c in chunks] == ["SETUP"]
    assert "1. Install the agent" in chunks[0]["text"] and "2. Register the host" in chunks[0]["text"]
