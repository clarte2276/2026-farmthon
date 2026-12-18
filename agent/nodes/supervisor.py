"""Multi-Agent Supervisor Orchestrator & shared structured handoff trace helper."""

from __future__ import annotations

from typing import Any, Dict, List

from agent.state import PlanableAgentState

STAGE_TO_AGENT: Dict[str, str] = {
    "validate_profile": "profile_validator",
    "vision_chat": "vision_interviewer",
    "recommend_candidates": "ontology_enricher",
    "compose_plans": "plan_composer",
    "modify_plan": "plan_modifier",
    "finalize_plan": "policy_grounder",
    "counselor_report": "counselor_analyst",
}

AGENT_ROLES: Dict[str, str] = {
    "supervisor": "Multi-Agent Orchestrator",
    "profile_validator": "Ontology Intake & Eligibility Agent",
    "vision_interviewer": "Vision Discovery Agent",
    "ontology_enricher": "Ontology & Policy RAG Knowledge Agent",
    "candidate_recommender": "Activity & Support Matching Agent",
    "plan_composer": "Plan Architecture Agent",
    "plan_modifier": "Interactive Simulation Agent",
    "budget_guard": "Symbolic Budget & Compliance Auditor",
    "policy_grounder": "Regulatory & Provenance Verification Agent",
    "counselor_analyst": "Counselor Case-Brief Synthesis Agent",
}


def make_trace(
    agent: str,
    decision: str,
    handoff_to: str = "END",
    ontology_applied: List[str] | None = None,
    details: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Create a structured handoff record visible in LangGraph state & LangSmith traces."""
    entry: Dict[str, Any] = {
        "agent": agent,
        "role": AGENT_ROLES.get(agent, agent),
        "ontology_applied": ontology_applied or [],
        "decision": decision,
        "handoff_to": handoff_to,
    }
    if details:
        entry["details"] = details
    return entry


def supervisor_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Inspect current stage & domain context and dispatch cleanly to the specialist agent pipeline."""
    stage = state.get("stage", "validate_profile")
    target = STAGE_TO_AGENT.get(stage, "profile_validator")
    profile = state.get("profile") or {}
    onto_ctx = state.get("ontology_context") or {}
    inferred_rules = list(onto_ctx.get("inferred_rules") or [])

    return {
        "active_agent": "supervisor",
        "next_agent": target,
        "agent_trace": [
            make_trace(
                agent="supervisor",
                decision=f"stage='{stage}' 요청을 '{target}'({AGENT_ROLES[target]}) 파이프라인으로 전달",
                handoff_to=target,
                ontology_applied=inferred_rules,
                details={
                    "stage": stage,
                    "sigungu_code": profile.get("sigungu_code") or "",
                    "primary_disability": profile.get("primary_disability") or "",
                },
            )
        ],
    }
