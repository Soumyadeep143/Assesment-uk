import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings
from app.errors import LLMError
from app.services.llm import OpenAICompatibleProvider, TransientProviderError, build_llm
from tests.conftest import answer, llm_with

DOC = b"Annual leave\nEmployees receive 24 days of paid annual leave per year.\n"
QUOTE = "Employees receive 24 days of paid annual leave"


def client(service):
    return TestClient(create_app(service), raise_server_exceptions=False)


def upload(c, *files):
    return c.post("/documents", files=[("files", f) for f in files])


def test_upload_query_delete_flow(make_service):
    c = client(make_service(llm=llm_with(answer("24 days.", QUOTE))))
    r = upload(c, ("leave.txt", DOC), ("robot.txt", b"The robot runs for 9 hours."))
    assert r.status_code == 201 and all(x["ok"] for x in r.json()["results"])
    assert c.get("/health").json()["documents"] == 2

    r = c.post("/query", json={"question": "How many days of paid annual leave?"})
    assert r.status_code == 200 and r.json()["citations"][0]["filename"] == "leave.txt"

    doc_id = c.get("/documents").json()[0]["doc_id"]
    assert c.delete(f"/documents/{doc_id}").status_code == 204
    assert c.delete(f"/documents/{doc_id}").status_code == 404
    assert c.delete("/sessions/default").status_code == 204


@pytest.mark.parametrize("file,status", [
    (("a.docx", b"x"), 415), (("a.pdf", b""), 422), (("a.pdf", b"%PDF-1.4 broken"), 422)])
def test_upload_status_codes(make_service, file, status):
    r = upload(client(make_service()), file)
    assert r.status_code == status and r.json()["results"][0]["message"]


def test_partial_failure_is_207_and_duplicate_is_409(make_service):
    c = client(make_service())
    assert upload(c, ("leave.txt", DOC), ("bad.exe", b"x")).status_code == 207
    assert upload(c, ("leave.txt", DOC)).status_code == 409


def test_oversized_upload_is_413(make_service):
    assert upload(client(make_service(max_file_mb=0.001)), ("a.txt", b"a" * 5000)).status_code == 413


def test_query_validation_and_empty_index(make_service):
    c = client(make_service())
    assert c.post("/query", json={"question": "hi"}).status_code == 409
    assert c.post("/query", json={}).status_code == 422
    assert c.post("/query", json={"question": "x", "top_k": 99}).status_code == 422
    assert c.post("/query", json={"question": "x", "session_id": "bad id!"}).status_code == 422


def test_llm_unavailable_is_503_with_sources(make_service):
    c = client(make_service())
    upload(c, ("leave.txt", DOC))
    r = c.post("/query", json={"question": "How many days of paid annual leave?"})
    assert r.status_code == 503 and r.json()["citations"] and r.json()["status"] == "llm_unavailable"


def test_swagger_is_served(make_service):
    c = client(make_service())
    assert c.get("/docs").status_code == 200
    assert "/query" in c.get("/openapi.json").json()["paths"]


def test_openai_compatible_provider_maps_http_errors():
    def provider(status, body=None):
        transport = httpx.MockTransport(lambda _: httpx.Response(status, json=body or {}))
        return OpenAICompatibleProvider("http://x/v1", "k", "m", 5, 0, transport=transport)

    ok = provider(200, {"choices": [{"message": {"content": "{}"}}]})
    assert ok.complete("s", "u") == "{}"
    with pytest.raises(TransientProviderError):
        provider(429).complete("s", "u")
    with pytest.raises(LLMError):
        provider(401).complete("s", "u")


def test_missing_key_does_not_crash_startup():
    llm = build_llm(Settings(_env_file=None, gemini_api_key=None))
    assert not llm.configured and "GEMINI_API_KEY" in llm.not_configured_reason


def test_overlap_must_be_smaller_than_chunk():
    with pytest.raises(ValueError):
        Settings(_env_file=None, chunk_size=300, chunk_overlap=300)
