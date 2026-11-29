"""Real embedding model + real sample documents. Downloads the model on first run.
Skip with:  pytest -m "not integration" """
import pytest

from app.config import ROOT, Settings
from app.services.embeddings import SentenceTransformerEmbedder
from app.services.llm import LLMClient
from app.services.rag_service import RAGService

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def service():
    settings = Settings(_env_file=None, persist_index=False)
    rag = RAGService(settings, SentenceTransformerEmbedder(settings.embedding_model), LLMClient(None))
    for path in sorted((ROOT / "data" / "sample_docs").iterdir()):
        rag.ingest(path.name, path.read_bytes())
    return rag


def test_paraphrased_question_finds_the_right_passage(service):
    found = service.retrieve("My laptop was stolen, how fast do I need to tell someone?")
    assert "lost or stolen device" in found.context[0].chunk["text"]


def test_out_of_domain_question_is_gated(service):
    assert service.retrieve("How do I bake a chocolate cake?").context == []


def test_real_index_survives_a_restart(tmp_path):
    settings = Settings(_env_file=None, index_dir=tmp_path)
    embedder = SentenceTransformerEmbedder(settings.embedding_model)
    first = RAGService(settings, embedder, LLMClient(None))
    first.ingest("a.txt", b"Annual leave\nEmployees receive 24 days of paid annual leave per year.\n")
    second = RAGService(settings, embedder, LLMClient(None))
    assert second.store._vectors.shape[1] == 384 and second.retrieve("holiday allowance").hits
