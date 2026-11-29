"""Regression tests for reported bugs (UI settings, index safety, citation checks)."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from app.api.main import create_app
from app.config import ROOT, Settings
from app.errors import IndexMismatch, ModelUnavailable
from app.services.embeddings import SentenceTransformerEmbedder
from app.services.generator import rewrite_question
from app.services.grounding import check_answer
from app.services.llm import LLMClient
from app.services.rag_service import RAGService
from app.services.vector_store import reindex
from tests.conftest import HashEmbedder

DOC = b"Annual leave\nEmployees receive 24 days of paid annual leave per year.\n"
UI = str(ROOT / "app" / "ui" / "streamlit_app.py")


# ------------------------------------------------ Bug 1: UI overrode server retrieval settings
def run_ui(monkeypatch, service, interact):
    """Drive the real Streamlit script; its HTTP calls go to the real API through TestClient."""
    client, sent = TestClient(create_app(service)), []

    def request(method, url, **kwargs):
        kwargs.pop("timeout", None)
        path = url.split("8000", 1)[1]
        if path == "/query":
            sent.append(kwargs["json"])
        return client.request(method, path, **kwargs)

    monkeypatch.setattr(httpx, "request", request)
    app = AppTest.from_file(UI, default_timeout=60)
    app.run()
    interact(app)
    assert not app.exception
    return app, sent


OVERRIDABLE = {"retrieval_mode", "top_k", "min_similarity", "rerank"}


def test_ui_sends_no_retrieval_settings_by_default(monkeypatch, make_service):
    service = make_service(min_similarity=0.11, top_k=2, retrieval_mode="dense")
    service.ingest("a.txt", DOC)
    _, sent = run_ui(monkeypatch, service, lambda app: app.chat_input[0].set_value("annual leave days").run())
    assert sent and not OVERRIDABLE & {k for k, v in sent[0].items() if v is not None}


def test_ui_override_starts_from_server_values_and_is_explicit(monkeypatch, make_service):
    service = make_service(min_similarity=0.11, top_k=2, retrieval_mode="dense")
    service.ingest("a.txt", DOC)

    def interact(app):
        next(c for c in app.sidebar.checkbox if c.label.startswith("Override")).check().run()
        app.chat_input[0].set_value("annual leave days").run()

    _, sent = run_ui(monkeypatch, service, interact)
    assert {k: sent[0][k] for k in OVERRIDABLE} == {"retrieval_mode": "dense", "top_k": 2,
                                                    "min_similarity": 0.11, "rerank": False}


def test_config_endpoint_reports_server_settings(make_service):
    body = TestClient(create_app(make_service(top_k=7))).get("/config").json()
    assert body["top_k"] == 7 and set(body) >= OVERRIDABLE


# ------------------------------------------------ Bug 2: saved index could be lost
class OtherEmbedder(HashEmbedder):
    name = "other-model"


def build(index_dir: Path, embedder=None):
    settings = Settings(_env_file=None, index_dir=index_dir, min_similarity=0.1)
    return RAGService(settings, embedder or HashEmbedder(), LLMClient(None))


def snapshot(folder: Path) -> dict:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def test_changing_the_model_refuses_to_load_and_leaves_files_untouched(tmp_path):
    build(tmp_path).ingest("a.txt", DOC)
    before = snapshot(tmp_path)
    with pytest.raises(IndexMismatch, match="reindex"):
        build(tmp_path, OtherEmbedder())
    assert snapshot(tmp_path) == before
    assert [d.filename for d in build(tmp_path).list_documents()] == ["a.txt"]


@pytest.mark.parametrize("damage", [
    lambda d: (d / "meta.json").write_text("{not json", encoding="utf-8"),
    lambda d: (d / "vectors.npy").write_bytes(b"garbage"),
    lambda d: (d / "vectors.npy").unlink(),
])
def test_a_damaged_index_is_never_silently_replaced(tmp_path, damage):
    build(tmp_path).ingest("a.txt", DOC)
    damage(tmp_path)
    before = snapshot(tmp_path)
    with pytest.raises(IndexMismatch):
        build(tmp_path)
    assert snapshot(tmp_path) == before


def test_index_records_its_configuration(tmp_path):
    build(tmp_path).ingest("a.txt", DOC)
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["embedding_model"] == "test-hash-embedder" and meta["dimension"] == 256
    assert meta["chunk_size"] == 900 and meta["chunk_overlap"] == 150


def test_reindex_is_a_dry_run_until_confirmed_and_keeps_a_backup(tmp_path):
    build(tmp_path).ingest("a.txt", DOC)
    before = snapshot(tmp_path)
    assert reindex(tmp_path, OtherEmbedder(), confirm=False)["changed"] is False
    assert snapshot(tmp_path) == before

    report = reindex(tmp_path, OtherEmbedder(), confirm=True)
    assert report["changed"] and snapshot(Path(report["backup"])) == before
    assert [d.filename for d in build(tmp_path, OtherEmbedder()).list_documents()] == ["a.txt"]


def test_api_starts_degraded_and_explains_an_index_mismatch(tmp_path, monkeypatch):
    build(tmp_path).ingest("a.txt", DOC)
    monkeypatch.setattr("app.api.main.build_service", lambda: build(tmp_path, OtherEmbedder()))
    with TestClient(create_app()) as client:
        health = client.get("/health").json()
        assert health["status"] == "unavailable" and "reindex" in health["error"]
        response = client.get("/documents")
        assert response.status_code == 503 and response.json()["error"] == "index_mismatch"


# ------------------------------------------------ Bug 3: citation checks
SOURCES = ["Employees receive 24 days of paid leave.", "Charging takes two hours from empty."]
Q1, Q2 = (1, "receive 24 days of paid leave"), (2, "takes two hours from empty")


def problems(answer, citations, quotes, question="q"):
    return " ".join(check_answer(answer, citations, quotes, SOURCES, question)[1])


def test_valid_citations_are_accepted():
    assert problems("Staff get 24 days [1].", [1], [Q1]) == ""
    assert problems("Staff get 24 days [1] and charging takes two hours [2].", [1, 2], [Q1, Q2]) == ""


@pytest.mark.parametrize("answer", ["Charging takes 2 hours [1].", "Charging takes two hours [1]."])
def test_number_words_and_digits_match(answer):
    assert check_answer(answer, [1], [(1, "takes two hours from empty")], [SOURCES[1]], "q")[1] == []


def test_wrong_number_written_as_a_word_is_rejected():
    assert "numbers" in problems("Charging takes five hours [2].", [2], [Q2])


def test_ordinary_use_of_number_words_is_not_flagged():
    assert problems("One of the two policies gives 24 days [1].", [1], [Q1]) == ""


def test_missing_citation_is_rejected():
    assert "no citation" in problems("Staff get 24 days.", [], [])


def test_fabricated_source_number_is_rejected():
    assert "do not exist" in problems("Staff get 24 days [5].", [5], [Q1])


def test_fabricated_quote_is_rejected_even_next_to_a_real_one():
    assert "not found" in problems("Staff get 24 days [1].", [1], [Q1, (1, "leave is unlimited for everyone")])


def test_every_cited_source_needs_its_own_quote():
    assert "no supporting quote" in problems("Staff get 24 days [1]. The robot flies [2].", [1, 2], [Q1])


def test_unsupported_number_is_rejected():
    assert "numbers" in problems("Staff get 30 days [1].", [1], [Q1])


def test_known_limit_unsupported_claim_without_numbers_still_passes():
    """Text matching cannot judge meaning. This documents the gap rather than hiding it."""
    assert problems("Staff may sell unused leave back to the company [1].", [1], [Q1]) == ""


# ------------------------------------------------ missing model gives a meaningful error, without network
def test_missing_model_is_reported_with_the_fix():
    with pytest.raises(ModelUnavailable, match="download_models.py"):
        SentenceTransformerEmbedder("no-such-org/no-such-model")


# ------------------------------------------------ Browser test: rewrite swapped in an earlier question
LEAVE_Q = "How many days of paid annual leave do full-time employees get?"


@pytest.mark.parametrize("question, rewritten, kept", [
    ("What is the allowance?", LEAVE_Q, False),
    ("And how long is it covered?", "How long is the annual leave covered?", True),
    (LEAVE_Q, LEAVE_Q, True),
])
def test_rewrite_may_not_replace_the_question_with_an_earlier_one(question, rewritten, kept):
    provider = type("Rewriter", (), {"complete": lambda self, system, user: json.dumps({"question": rewritten})})()
    llm = LLMClient(provider, max_retries=0)
    result, warning = rewrite_question(llm, question, [(LEAVE_Q, "24 days.")])
    assert result == (rewritten if kept else question)
    assert (warning is None) == kept
