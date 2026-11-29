"""Session handling around the compiled graph. One checkpoint thread per session."""
import logging
import threading
from collections import OrderedDict

from langgraph.checkpoint.memory import MemorySaver

from ..config import Settings
from ..errors import FaultInjectionDisabled, SessionNotFound
from ..graph.render import public_quiz
from ..graph.workflow import RECURSION_LIMIT, build_graph
from .llm import LLMClient

log = logging.getLogger("study.service")


class StudyAssistant:
    def __init__(self, llm: LLMClient, settings: Settings):
        self.llm, self.settings = llm, settings
        self.checkpointer = MemorySaver()
        self.graph = build_graph(llm, settings, self.checkpointer)
        self._locks: OrderedDict[str, threading.Lock] = OrderedDict()
        self._guard = threading.Lock()

    def _lock_for(self, session_id: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.setdefault(session_id, threading.Lock())
            self._locks.move_to_end(session_id)
            while len(self._locks) > self.settings.max_sessions:   # forget the least recently used session
                old, _ = self._locks.popitem(last=False)
                self.checkpointer.delete_thread(old)
            return lock

    def _config(self, session_id: str) -> dict:
        return {"configurable": {"thread_id": session_id}, "recursion_limit": RECURSION_LIMIT}

    def chat(self, session_id: str, message: str, fault: dict | None = None) -> dict:
        if fault and not self.settings.enable_fault_injection:
            raise FaultInjectionDisabled("Set ENABLE_FAULT_INJECTION=true to simulate failures.")
        with self._lock_for(session_id):
            try:
                state = self.graph.invoke({"message": message, "fault": fault, "extra": session_id},
                                          self._config(session_id))
            except Exception:
                log.exception("graph execution failed")
                return {"reply": "Something went wrong while handling that. Please try again.", "status": "failed",
                        "outputs": [], "trace": [{"node": "service", "decision": "error",
                                                  "reason": "unhandled graph error, see server log"}]}
        return {"reply": state["reply"][0], "status": state["status"], "outputs": state["outputs"],
                "trace": state["trace"]}

    def memory(self, session_id: str) -> dict:
        values = self.graph.get_state(self._config(session_id)).values
        if not values:
            raise SessionNotFound(f"No session '{session_id}'.")
        quiz = values.get("quiz")
        pending = values.get("pending")
        return {"profile": values.get("profile") or {}, "plan": values.get("plan"),
                "current_topic": values.get("current_topic"),
                "quiz": public_quiz(quiz) if quiz else None,
                "pending": {"action": pending["action"], "missing": pending["missing"]} if pending else None,
                "history": values.get("history") or []}

    def reset(self, session_id: str) -> None:
        self.checkpointer.delete_thread(session_id)
        with self._guard:
            self._locks.pop(session_id, None)
