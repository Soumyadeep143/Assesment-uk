"""Streamlit front end. It only talks to the FastAPI backend. Run: streamlit run app/ui/streamlit_app.py"""
import os
import uuid

import httpx
import streamlit as st

API = os.getenv("RAG_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Document Q&A", page_icon="📄", layout="wide")
st.session_state.setdefault("session_id", uuid.uuid4().hex[:16])
st.session_state.setdefault("turns", [])
st.session_state.setdefault("uploader_key", 0)


def call(method: str, path: str, **kwargs):
    try:
        return httpx.request(method, API + path, timeout=180, **kwargs)
    except httpx.HTTPError:
        st.error(f"Cannot reach the API at {API}. Start it with: uvicorn app.api.main:app --port 8000")
        st.stop()


def show_result(data: dict):
    {"answered": st.markdown, "not_found": st.info, "llm_unavailable": st.warning}[data["status"]](data["answer"])
    for conflict in data["conflicts"]:
        st.warning(f"Sources disagree: {conflict}")
    for warning in data["warnings"]:
        st.caption(f"⚠️ {warning}")
    for c in data["citations"]:
        with st.expander(f"[{c['source']}] {c['filename']} · page {c['page']} · {c['section'] or 'no heading'}"):
            st.text(c["snippet"])
            if c["also_in"]:
                st.caption("Same text also in: " + ", ".join(c["also_in"]))
    with st.expander("Retrieval details"):
        st.caption(f"Searched for: {data['standalone_question']}")
        st.dataframe(data["retrieved"], use_container_width=True)


health = call("GET", "/health").json()
if health["status"] != "ok":
    st.error(health["error"])
    st.stop()
server = call("GET", "/config").json()
documents = call("GET", "/documents").json()

with st.sidebar:
    st.header("Documents")
    if not health["llm_configured"]:
        st.warning(health["llm_message"])
    files = st.file_uploader("PDF or TXT", type=["pdf", "txt"], accept_multiple_files=True,
                             key=f"uploader-{st.session_state.uploader_key}")
    if st.button("Index files", disabled=not files):
        with st.spinner("Indexing…"):
            reply = call("POST", "/documents", files=[("files", (f.name, f.getvalue())) for f in files])
        body = reply.json()
        st.session_state.upload_messages = (
            [(r["ok"], f"{r['filename']}: " + (f"{r['document']['chunk_count']} chunks" if r["ok"] else r["message"]))
             for r in body["results"]] if "results" in body else [(False, body.get("message", "Upload failed"))])
        st.session_state.uploader_key += 1
        st.rerun()
    for ok, message in st.session_state.get("upload_messages", []):
        (st.success if ok else st.error)(message)

    for d in documents:
        left, right = st.columns([5, 1])
        left.caption(f"**{d['filename']}** · {d['pages']} page(s) · {d['chunk_count']} chunks")
        if right.button("", icon=":material/delete:", key=d["doc_id"], help=f"Delete {d['filename']}"):
            call("DELETE", f"/documents/{d['doc_id']}")
            st.rerun()

    st.header("Retrieval")
    selected = st.multiselect("Search only in", [d["filename"] for d in documents])
    overrides = {}
    if st.checkbox("Override server settings", help="Off: the API uses its own configuration (.env)."):
        modes = ["hybrid", "dense", "bm25"]
        overrides = {
            "retrieval_mode": st.selectbox("Mode", modes, index=modes.index(server["retrieval_mode"])),
            "top_k": st.slider("Top K", 1, 20, server["top_k"]),
            "min_similarity": st.slider("Minimum similarity", -1.0, 1.0, float(server["min_similarity"]), 0.01,
                                        help="A relevance cut-off, not a probability that the answer is correct."),
            "rerank": st.checkbox("Rerank with cross-encoder", value=server["rerank"]),
        }
    else:
        st.caption(f"Using server settings: {server['retrieval_mode']}, top {server['top_k']}, minimum similarity "
                   f"{server['min_similarity']:.2f}, rerank {'on' if server['rerank'] else 'off'}.")
    if st.button("New conversation"):
        call("DELETE", f"/sessions/{st.session_state.session_id}")
        st.session_state.turns = []
        st.session_state.session_id = uuid.uuid4().hex[:16]
        st.rerun()

st.title("📄 Ask your documents")
for question, result in st.session_state.turns:
    st.chat_message("user").write(question)
    with st.chat_message("assistant"):
        show_result(result)

if question := st.chat_input("Ask a question about the uploaded documents"):
    st.chat_message("user").write(question)
    payload = {"question": question, "session_id": st.session_state.session_id, **overrides,
               "doc_ids": [d["doc_id"] for d in documents if d["filename"] in selected] or None}
    with st.chat_message("assistant"):
        with st.spinner("Searching and answering…"):
            reply = call("POST", "/query", json=payload)
        body = reply.json()
        if "status" in body:
            st.session_state.turns.append((question, body))
            show_result(body)
        else:
            st.error(body.get("message") or body.get("detail") or f"Request failed ({reply.status_code})")
