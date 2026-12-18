"""Planable Neuro-Symbolic Multi-Agent LangGraph StateGraph with explicit supervisor handoffs."""

from __future__ import annotations

from typing import Literal, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent.nodes.candidate_review import candidate_policy_retriever_node, candidate_reviewer_node
from agent.nodes import (
    budget_guard_node,
    candidate_recommender_node,
    counselor_analyst_node,
    ontology_enricher_node,
    plan_composer_node,
    plan_modifier_node,
    policy_grounder_node,
    profile_validator_node,
    supervisor_node,
    vision_interviewer_node,
)
from agent.nodes.supervisor import STAGE_TO_AGENT, recommendation_supervisor_node
from agent.state import PlanableAgentState


def route_from_supervisor(
    state: PlanableAgentState,
) -> Literal[
    "profile_validator",
    "vision_interviewer",
    "ontology_enricher",
    "plan_composer",
    "plan_modifier",
    "policy_grounder",
    "counselor_analyst",
]:
    target = state.get("next_agent") or STAGE_TO_AGENT.get(state.get("stage", "validate_profile"), "profile_validator")
    valid = {
        "profile_validator",
        "vision_interviewer",
        "ontology_enricher",
        "plan_composer",
        "plan_modifier",
        "policy_grounder",
        "counselor_analyst",
    }
    return target if target in valid else "profile_validator"


def route_budget_check(state: PlanableAgentState) -> Literal["recompose", "done"]:
    stage = state.get("stage", "")
    budget_valid = bool(state.get("budget_valid", True))
    retry_count = int(state.get("budget_retry_count") or 0)
    if stage == "compose_plans" and (not budget_valid) and retry_count < 2:
        return "recompose"
    return "done"


def route_recommendation_review(state: PlanableAgentState) -> str:
    return state["next_agent"]


def build_planable_graph(checkpointer: Optional[MemorySaver] | Literal[False] = None):
    """Compile the Neuro-Symbolic Multi-Agent Planable StateGraph."""
    builder = StateGraph(PlanableAgentState)

    builder.add_node("supervisor", supervisor_node)
    builder.add_node("profile_validator", profile_validator_node)
    builder.add_node("vision_interviewer", vision_interviewer_node)
    builder.add_node("ontology_enricher", ontology_enricher_node)
    builder.add_node("candidate_recommender", candidate_recommender_node)
    builder.add_node("candidate_reviewer", candidate_reviewer_node)
    builder.add_node("recommendation_supervisor", recommendation_supervisor_node)
    builder.add_node("candidate_policy_retriever", candidate_policy_retriever_node)
    builder.add_node("plan_composer", plan_composer_node)
    builder.add_node("plan_modifier", plan_modifier_node)
    builder.add_node("budget_guard", budget_guard_node)
    builder.add_node("policy_grounder", policy_grounder_node)
    builder.add_node("counselor_analyst", counselor_analyst_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "profile_validator": "profile_validator",
            "vision_interviewer": "vision_interviewer",
            "ontology_enricher": "ontology_enricher",
            "plan_composer": "plan_composer",
            "plan_modifier": "plan_modifier",
            "policy_grounder": "policy_grounder",
            "counselor_analyst": "counselor_analyst",
        },
    )

    builder.add_edge("profile_validator", END)
    builder.add_edge("vision_interviewer", END)
    builder.add_edge("ontology_enricher", "candidate_recommender")
    builder.add_edge("candidate_recommender", "candidate_reviewer")
    builder.add_edge("candidate_reviewer", "recommendation_supervisor")
    builder.add_conditional_edges(
        "recommendation_supervisor",
        route_recommendation_review,
        {
            "candidate_recommender": "candidate_recommender",
            "candidate_policy_retriever": "candidate_policy_retriever",
            "END": END,
        },
    )
    builder.add_edge("candidate_policy_retriever", "candidate_recommender")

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
    builder.add_edge("counselor_analyst", END)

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
