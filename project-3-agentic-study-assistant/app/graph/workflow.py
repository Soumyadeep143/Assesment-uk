"""LangGraph wiring. Every cycle is bounded: retries by MAX_TOOL_ATTEMPTS, multi-step turns by
MAX_STEPS_PER_TURN, and LangGraph's recursion limit is a final backstop."""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from ..config import Settings
from ..services.llm import LLMClient
from ..state.schemas import AgentState
from .nodes import Nodes

RECURSION_LIMIT = 40


def build_graph(llm: LLMClient, settings: Settings, checkpointer=None):
    n = Nodes(llm, settings)
    g = StateGraph(AgentState)
    for name in ("validate_input", "classify_intent", "decide", "ask_clarification", "reply_directly",
                 "execute_tool", "validate_result", "recover", "update_state", "respond"):
        g.add_node(name, getattr(n, name))

    g.add_edge(START, "validate_input")
    g.add_conditional_edges("validate_input", n.after_input, ["classify_intent", "respond"])
    g.add_edge("classify_intent", "decide")
    g.add_conditional_edges("decide", n.after_decide,
                            ["execute_tool", "ask_clarification", "reply_directly", "decide", "respond"])
    g.add_edge("execute_tool", "validate_result")
    g.add_conditional_edges("validate_result", n.after_validation, ["update_state", "execute_tool", "recover"])
    g.add_conditional_edges("update_state", n.after_update, ["decide", "respond"])
    for name in ("ask_clarification", "reply_directly", "recover"):
        g.add_edge(name, "respond")
    g.add_edge("respond", END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())
