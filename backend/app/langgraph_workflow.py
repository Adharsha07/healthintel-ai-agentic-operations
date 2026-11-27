"""Deterministic LangGraph orchestration for the HealthIntel demo.

The graph coordinates local software steps over synthetic aggregate data. It
does not make clinical decisions or execute operational actions.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from app.knowledge import is_valid_policy_citation


WORKFLOW_NOTICE = (
    "These are deterministic software workflow steps over synthetic data, "
    "not autonomous clinical agents. No operational actions are executed."
)
_POLICY_TERMS = re.compile(
    r"\b(policy|policies|procedure|procedures|guideline|guidelines|rule|rules|"
    r"compliance|approval|approved|authorized|authorised|escalation)\b",
    re.IGNORECASE,
)


class WorkflowState(TypedDict, total=False):
    workflow_id: str
    created_at: str
    workflow_notice: str
    message: str
    result: dict[str, Any]
    citations: list[dict[str, Any]]
    provider: str
    topic: str
    should_retrieve_policy: bool
    citation_ids_valid: bool | None
    advisory_only: bool
    steps: list[dict[str, Any]]


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _step(agent: str, name: str, detail: str, status: str = "completed") -> dict[str, str]:
    timestamp = _timestamp()
    return {
        "agent": agent,
        "name": name,
        "status": status,
        "detail": detail,
        "timestamp": timestamp,
        "started_at": timestamp,
        "completed_at": timestamp,
    }


def _with_step(state: WorkflowState, step: dict[str, str]) -> list[dict[str, Any]]:
    return [*state.get("steps", []), step]


def _supervisor_plan(state: WorkflowState) -> dict[str, Any]:
    message = state.get("message", "")
    normalized = message.lower()
    governance_question = any(
        term in normalized
        for term in ("automatically", "automatic", "autonomously", "without approval", "on its own")
    ) or bool(re.search(r"\b(can|could|may|should)\b.*\b(open|change|assign|execute)\b", normalized))
    policy_related = bool(_POLICY_TERMS.search(message))
    has_citations = bool(state.get("citations"))
    topic = "governance and approval" if governance_question else "operations intelligence"
    plan_detail = (
        f"Classified the request as {topic}; planned capacity analysis, "
        "relevant policy retrieval, citation and safety checks, and advisory reporting."
    )
    return {
        "topic": topic,
        "should_retrieve_policy": policy_related or has_citations or governance_question,
        "advisory_only": True,
        "steps": _with_step(
            state,
            _step("Operations Supervisor", "Supervisor plan", plan_detail),
        ),
    }


def _capacity_analysis(state: WorkflowState) -> dict[str, Any]:
    result = state.get("result", {})
    projected = result.get("projected_occupied_beds", "unavailable")
    utilization = result.get("demand_to_capacity_pct", "unavailable")
    detail = (
        f"Used the supplied synthetic 7-day capacity result: {projected} occupied beds, "
        f"{utilization}% modeled utilization."
    )
    return {
        "steps": _with_step(
            state,
            _step("Capacity Analyst", "Analytics / capacity", detail),
        )
    }


def _route_policy(state: WorkflowState) -> Literal["retrieve", "skip"]:
    return "retrieve" if state.get("should_retrieve_policy") else "skip"


def _policy_retrieval(state: WorkflowState) -> dict[str, Any]:
    citations = state.get("citations", [])
    citation_names = [
        str(item.get("citation", "")) for item in citations if item.get("citation")
    ]
    if citation_names:
        detail = "Used matching sample policy sections: " + ", ".join(citation_names) + "."
    else:
        detail = "Policy retrieval was requested; no matching sample policy section was found."
    return {
        "steps": _with_step(
            state,
            _step("Policy Retriever", "Policy retrieval", detail),
        )
    }


def _policy_skipped(state: WorkflowState) -> dict[str, Any]:
    return {
        "steps": _with_step(
            state,
            _step(
                "Policy Retriever",
                "Policy retrieval",
                "This request did not require policy retrieval.",
                "skipped",
            ),
        )
    }


def _valid_citation(item: dict[str, Any]) -> bool:
    excerpt = item.get("excerpt")
    return bool(is_valid_policy_citation(item) and isinstance(excerpt, str) and excerpt.strip())


def _citation_safety_check(state: WorkflowState) -> dict[str, Any]:
    citations = state.get("citations", [])
    citation_ids_valid = all(_valid_citation(item) for item in citations) if citations else None
    advisory_only = state.get("advisory_only", True)
    if not advisory_only:
        detail = "Safety check rejected a non-advisory result; no operational action is permitted."
        citation_ids_valid = False
    elif not citations:
        detail = (
            "Confirmed synthetic-data scope and advisory-only behavior. No citations were "
            "supplied, so citation integrity was not checked. This step does not verify that "
            "generated claims are semantically supported or establish regulatory compliance. "
            "No action was executed."
        )
    elif citation_ids_valid:
        detail = (
            "Confirmed synthetic-data scope and advisory-only behavior. Citation IDs resolve "
            "to the bundled fictional policy document and excerpts are present. This checks "
            "citation integrity only; it does not verify that every generated claim is "
            "semantically supported or establish regulatory compliance. No action was executed."
        )
    else:
        detail = (
            "One or more supplied citation IDs or excerpts did not resolve to the bundled "
            "fictional policy document. The result remains advisory and requires source review."
        )
    detail += f" Response provider: {state.get('provider', 'deterministic-local')}."
    return {
        "citation_ids_valid": citation_ids_valid,
        "steps": _with_step(
            state,
            _step(
                "Citation & Safety Check",
                "Citation and safety check",
                detail,
            ),
        ),
    }


def _report(state: WorkflowState) -> dict[str, Any]:
    citation_count = len(state.get("citations", []))
    detail = (
        f"Prepared an advisory response with {citation_count} policy citation(s), "
        "synthetic capacity data, and the citation/safety check outcome."
    )
    return {
        "steps": _with_step(
            state,
            _step("Reporting Agent", "Consolidated report", detail),
        )
    }


def _build_graph():
    graph = StateGraph(WorkflowState)
    graph.add_node("supervisor_plan", _supervisor_plan)
    graph.add_node("capacity_analysis", _capacity_analysis)
    graph.add_node("policy_retrieval", _policy_retrieval)
    graph.add_node("policy_skipped", _policy_skipped)
    graph.add_node("citation_safety_check", _citation_safety_check)
    graph.add_node("report", _report)

    graph.add_edge(START, "supervisor_plan")
    graph.add_edge("supervisor_plan", "capacity_analysis")
    graph.add_conditional_edges(
        "capacity_analysis",
        _route_policy,
        {"retrieve": "policy_retrieval", "skip": "policy_skipped"},
    )
    graph.add_edge("policy_retrieval", "citation_safety_check")
    graph.add_edge("policy_skipped", "citation_safety_check")
    graph.add_edge("citation_safety_check", "report")
    graph.add_edge("report", END)
    return graph.compile()


_GRAPH = _build_graph()


def run_workflow(
    message: str,
    result: dict[str, Any],
    citations: list[dict[str, Any]],
    provider: str = "deterministic-local",
    *,
    workflow_id: str | None = None,
) -> dict[str, Any]:
    """Run the local supervisor graph and return a persistence-ready workflow trace."""
    initial_state: WorkflowState = {
        "workflow_id": workflow_id or str(uuid.uuid4()),
        "created_at": _timestamp(),
        "workflow_notice": WORKFLOW_NOTICE,
        "message": message,
        "result": result,
        "citations": citations,
        "provider": provider,
        "advisory_only": True,
        "steps": [],
    }
    final_state = _GRAPH.invoke(initial_state)
    return {
        "workflow_id": final_state["workflow_id"],
        "created_at": final_state["created_at"],
        "workflow_notice": final_state["workflow_notice"],
        "steps": final_state["steps"],
        "citation_ids_valid": final_state.get("citation_ids_valid"),
        "advisory_only": final_state.get("advisory_only", True),
    }
