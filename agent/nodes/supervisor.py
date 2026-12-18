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
    "candidate_reviewer": "Recommendation Review Agent",
    "candidate_policy_retriever": "Policy Evidence Search Agent",
    "recommendation_supervisor": "Recommendation Supervisor",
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

    updates: Dict[str, Any] = {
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
    if stage == "recommend_candidates":
        updates.update(
            candidates=[], candidate_pool=[], candidate_citations={},
            recommendation_review={
                "required_ids": [], "missing_evidence_ids": [], "unavailable_device_terms": [],
                "model_required_ids": [], "source": "local_rules",
            },
            recommendation_revisions=0,
        )
    return updates


def recommendation_supervisor_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Dispatch a single revision using the independent review, then publish the grounded result."""
    review = state["recommendation_review"]
    required = review["required_ids"]
    missing_evidence = review["missing_evidence_ids"]
    unavailable_device_terms = review["unavailable_device_terms"]
    revisions = state.get("recommendation_revisions", 0)
    if not revisions and (required or missing_evidence):
        target = "candidate_policy_retriever" if missing_evidence else "candidate_recommender"
        decision = "근거 재조회 후 후보 재선택" if missing_evidence else "누락된 요청을 반영해 후보 재선택"
        revisions += 1
    else:
        target = "END"
        unresolved = required or missing_evidence or unavailable_device_terms
        decision = "확인이 필요한 항목을 표시하고 검토 완료" if unresolved else "검토 완료"

    candidates = list(state.get("candidates") or [])
    context = dict(state.get("ontology_context") or {})
    if target == "END":
        notices = []
        if required:
            notices.append("말씀하신 활동이나 도움 중 일부는 맞는 후보를 찾지 못했어요.")
        if unavailable_device_terms:
            names = ", ".join(unavailable_device_terms)
            notices.append(f"입력한 조건에서 {names} 후보를 찾지 못했어요. 이용할 수 있는 보조기기는 담당 기관에 확인해 주세요.")
        if missing_evidence:
            notices.append("일부 지원은 지역이나 기관에 따라 달라요. 담당 기관에 이용 조건을 확인해 주세요.")
            for index, candidate in enumerate(candidates):
                if candidate["id"] in missing_evidence:
                    candidates[index] = {
                        **candidate,
                        "ontology_badges": [*candidate["ontology_badges"], "지원 조건 확인 필요"],
                    }
        context["candidate_review_notice"] = " ".join(notices)

    return {
        "active_agent": "recommendation_supervisor",
        "next_agent": target,
        "recommendation_revisions": revisions,
        "ontology_context": context,
        "candidates": candidates,
        "agent_trace": [make_trace(
            "recommendation_supervisor", decision, target,
            details={
                **review,
                "revision": revisions,
                "candidate_ids": [candidate["id"] for candidate in candidates],
            },
        )],
    }
