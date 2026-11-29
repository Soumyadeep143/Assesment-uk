"""Streamlit front end for the agent API. Run: streamlit run app/ui/streamlit_app.py"""
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import streamlit as st

API = os.getenv("STUDY_API_URL", "http://127.0.0.1:8001")

st.set_page_config(page_title="AI Study Assistant", page_icon="🎓", layout="wide")
st.session_state.setdefault("session_id", uuid.uuid4().hex[:16])
st.session_state.setdefault("turns", [])
st.session_state.setdefault("pending", None)   # (message, future) while the agent is working
st.session_state.setdefault("error", None)
busy = st.session_state.pending is not None


@st.cache_resource
def workers() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=4)


def call(method: str, path: str, **kwargs):
    try:
        return httpx.request(method, API + path, timeout=240, **kwargs)
    except httpx.HTTPError:
        st.error(f"Cannot reach the API at {API}. Start it with: uvicorn app.api.main:app --port 8001")
        st.stop()


def show(result: dict):
    st.markdown(result["reply"])
    with st.expander(f"Why the agent did this ({result['status']})"):
        for i, t in enumerate(result["trace"], 1):
            st.markdown(f"{i}. `{t['node']}` → **{t['decision']}** — {t['reason']}")


health = call("GET", "/health").json()
with st.sidebar:
    st.header("Session")
    if not health["llm_configured"]:
        st.warning(health["llm_message"])
    if st.button("New session", disabled=busy):
        call("DELETE", f"/sessions/{st.session_state.session_id}")
        st.session_state.session_id, st.session_state.turns = uuid.uuid4().hex[:16], []
        st.rerun()

    fault = None
    if health["fault_injection"]:
        st.subheader("Failure demo")
        if st.session_state.pop("clear_fault", False):   # a fault applies to one message only
            st.session_state.fault_target = "(none)"
        target = st.selectbox("Break the next call to", ["(none)", "classifier", "study_plan", "explain_topic",
                                                         "generate_quiz", "evaluate_answer"], key="fault_target")
        mode = st.selectbox("How", ["invalid_output", "provider_error", "wrong_shape"])
        times = st.slider("Failing attempts", 1, 3, 1)
        if target != "(none)":
            fault = {"target": target, "mode": mode, "times": times}

    memory = call("GET", f"/sessions/{st.session_state.session_id}")
    if memory.status_code == 200:
        data = memory.json()
        st.subheader("Memory")
        st.json({"profile": data["profile"], "current_topic": data["current_topic"], "pending": data["pending"],
                 "plan_topics": [s["topic"] for s in data["plan"]["sessions"]] if data["plan"] else []})

st.title("🎓 AI Study Assistant")
for message, result in st.session_state.turns:
    st.chat_message("user").write(message)
    with st.chat_message("assistant"):
        show(result)

if st.session_state.error:
    st.error(st.session_state.error)

# The request runs in a worker thread. Streamlit restarts this script on any interaction; the future
# survives that, so a reply is never lost and a message is never sent twice.
message = st.chat_input("e.g. Make me a 10 hour Python study plan", disabled=busy)
if message and not busy:
    payload = {"session_id": st.session_state.session_id, "message": message, "simulate_failure": fault}
    st.session_state.pending = (message, workers().submit(httpx.post, API + "/chat", json=payload, timeout=240))
    st.session_state.error = None
    st.session_state.clear_fault = fault is not None
    st.rerun()

if busy:
    message, future = st.session_state.pending
    st.chat_message("user").write(message)
    with st.chat_message("assistant"):
        tick = st.empty()
        with st.spinner("Thinking…"):
            while not future.done():
                time.sleep(0.2)
                tick.empty()   # gives Streamlit a point where it can act on a pending rerun
    try:
        body = future.result().json()
        if "reply" in body:
            st.session_state.turns.append((message, body))
        else:
            detail = body.get("message") or body.get("detail")
            st.session_state.error = detail[0]["msg"] if isinstance(detail, list) else str(detail)
    except (httpx.HTTPError, ValueError):
        st.session_state.error = f"The API at {API} did not answer. Check that it is running, then send again."
    st.session_state.pending = None
    st.rerun()
