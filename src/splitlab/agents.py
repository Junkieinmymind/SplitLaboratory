"""Small agent workflow: deterministic underwriter -> explanation agent.

When LangGraph is installed, the same two-node flow is compiled as a graph.
Without the optional package, a transparent Python pipeline is used.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, TypedDict

from splitlab.explanations import explain_decision
from splitlab.risk import calculate_limit


class WorkflowState(TypedDict, total=False):
    application: dict[str, Any]
    decision: dict[str, int | str | bool]
    explanation: str
    explanation_mode: str


def _underwriter(state: WorkflowState) -> WorkflowState:
    decision = calculate_limit(**state["application"])
    return {"decision": decision.to_dict()}


def _explainer(state: WorkflowState) -> WorkflowState:
    explanation, mode = explain_decision(state["decision"])
    return {"explanation": explanation, "explanation_mode": mode}


@lru_cache(maxsize=1)
def _compiled_graph():
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        return None

    graph = StateGraph(WorkflowState)
    graph.add_node("underwriter", _underwriter)
    graph.add_node("explainer", _explainer)
    graph.add_edge(START, "underwriter")
    graph.add_edge("underwriter", "explainer")
    graph.add_edge("explainer", END)
    return graph.compile()


def run_assessment(application: dict[str, Any]) -> dict[str, Any]:
    graph = _compiled_graph()
    if graph is not None:
        return graph.invoke({"application": application})

    state: WorkflowState = {"application": application}
    state.update(_underwriter(state))
    state.update(_explainer(state))
    return dict(state)
