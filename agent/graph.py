"""Main Planable LangGraph StateGraph assembly with MemorySaver & LangSmith observability."""

from __future__ import annotations

from typing import Literal, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import (
    budget_guard_node,
    candidate_recommender_node,
    ontology_enricher_node,
    plan_composer_node,
    plan_modifier_node,
    policy_grounder_node,
    profile_validator_node,
    vision_interviewer_node,
)
from agent.state import PlanableAgentState


def route_by_stage(
    state: PlanableAgentState,
) -> Literal[
    "profile_validator",
    "vision_interviewer",
    "ontology_enricher",
    "plan_composer",
    "plan_modifier",
    "policy_grounder",
]:
    stage = state.get("stage", "validate_profile")
    mapping = {
        "validate_profile": "profile_validator",
        "vision_chat": "vision_interviewer",
        "recommend_candidates": "ontology_enricher",
        "compose_plans": "plan_composer",
        "modify_plan": "plan_modifier",
        "finalize_plan": "policy_grounder",
    }
    return mapping.get(stage, "profile_validator")


def route_budget_check(state: PlanableAgentState) -> Literal["recompose", "done"]:
    stage = state.get("stage", "")
    budget_valid = bool(state.get("budget_valid", True))
    retry_count = int(state.get("budget_retry_count") or 0)
    if stage == "compose_plans" and (not budget_valid) and retry_count < 2:
        return "recompose"
    return "done"


def build_planable_graph(checkpointer: Optional[MemorySaver] | Literal[False] = None):
    """Compile the unified 6-stage Planable StateGraph."""
    builder = StateGraph(PlanableAgentState)

    builder.add_node("profile_validator", profile_validator_node)
    builder.add_node("vision_interviewer", vision_interviewer_node)
    builder.add_node("ontology_enricher", ontology_enricher_node)
    builder.add_node("candidate_recommender", candidate_recommender_node)
    builder.add_node("plan_composer", plan_composer_node)
    builder.add_node("plan_modifier", plan_modifier_node)
    builder.add_node("budget_guard", budget_guard_node)
    builder.add_node("policy_grounder", policy_grounder_node)

    builder.add_conditional_edges(
        START,
        route_by_stage,
        {
            "profile_validator": "profile_validator",
            "vision_interviewer": "vision_interviewer",
            "ontology_enricher": "ontology_enricher",
            "plan_composer": "plan_composer",
            "plan_modifier": "plan_modifier",
            "policy_grounder": "policy_grounder",
        },
    )

    builder.add_edge("profile_validator", END)
    builder.add_edge("vision_interviewer", END)
    builder.add_edge("ontology_enricher", "candidate_recommender")
    builder.add_edge("candidate_recommender", END)

    builder.add_edge("plan_composer", "budget_guard")
    builder.add_edge("plan_modifier", "budget_guard")
    builder.add_conditional_edges(
        "budget_guard",
        route_budget_check,
        {
            "recompose": "plan_composer",
            "done": END,
        },
    )

    builder.add_edge("policy_grounder", END)

    return builder.compile(checkpointer=MemorySaver() if checkpointer is None else checkpointer)


_GRAPH = None


def get_planable_graph():
    global _GRAPH
    if _GRAPH is None:
        # API requests hydrate from SQLite so no second, unbounded copy of private data is kept.
        _GRAPH = build_planable_graph(checkpointer=False)
    return _GRAPH


def get_graph_mermaid() -> str:
    return get_planable_graph().get_graph().draw_mermaid()
