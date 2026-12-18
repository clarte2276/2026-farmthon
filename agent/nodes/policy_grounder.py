"""Step 06 Node: Ground finalized plan with BenefitRules (16) and Policy RAG citations."""

from __future__ import annotations

from typing import Any, Dict, List

from agent.nodes.supervisor import make_trace
from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.presentation import INSPECTION, NO_COVERAGE, PREAPPROVAL, ZERO_COPAY, citation_for_display, policy_detail
from agent.state import PlanableAgentState
from agent.tools import get_nhis_benefit_rules, search_policy_chunks


def policy_grounder_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Attach HermiT R1/R4/R5/R6/R7/R8 checklist and real policy citations to the finalized plan."""
    store = get_ontology_store()
    profile = state.get("profile") or {}
    onto_ctx = state.get("ontology_context") or {}
    plans = state.get("plans") or []
    idx = int(state.get("active_plan_index") or 0)
    active_plan = plans[idx] if plans and idx < len(plans) else {"items": []}

    dcode = normalize_disability_code(profile.get("primary_disability") or "D00")
    income = profile.get("income_bracket") or "general"
    is_low_income = income in ("basic_livelihood", "near_poverty")

    checklist: List[Dict[str, Any]] = []
    matched_rules: List[Dict[str, Any]] = []
    search_terms: List[str] = ["개인예산제", "이용계획"]

    # 1. R1 / R8 Pilot region application procedure
    if onto_ctx.get("is_pilot_2026_r1"):
        checklist.append({
            "rule_id": "R1_R8",
            "severity": "success",
            "title": "시범지역에서 상담받을 수 있어요",
            "detail": "가까운 행정복지센터나 담당 복지관에서 개인예산 이용 방법을 물어보세요.",
        })
    else:
        checklist.append({
            "rule_id": "R1_INFO",
            "severity": "info",
            "title": "상담할 때 이 계획을 보여 주세요",
            "detail": "시범지역이 아니어도 복지관에 하고 싶은 활동을 이야기해 볼 수 있어요.",
        })

    # 2. R7 Coverage gap notice
    if onto_ctx.get("coverage_gap_disabilities"):
        checklist.append({
            "rule_id": "R7",
            "severity": "warning",
            "title": NO_COVERAGE,
            "detail": "보조기기가 필요하면 한국장애인고용공단이나 보건복지부의 지원을 알아보세요.",
        })

    # 3. Inspect active plan items for R4, R5, R6 & BenefitRule(16)
    seen_rule_ids = set()
    for it in active_plan.get("items", []):
        if int(it.get("count", 0)) <= 0:
            continue
        title = it.get("title", "")
        search_terms.append(title)
        cand_id = it.get("candidate_id", "")
        dev = None
        if it.get("source_type") == "assistive_device" and cand_id.startswith("dev_"):
            dev = store.devices_by_id.get(cand_id.replace("dev_", "", 1))

        if dev:
            if dev.get("inferred_inspection_required"):
                checklist.append({
                    "rule_id": "R4",
                    "severity": "warning",
                    "title": f"{INSPECTION} · {title}",
                    "detail": "기기를 받은 뒤 전문의에게 확인서를 받아 건강보험공단에 내세요.",
                })
            if dev.get("inferred_high_cost_preapproval"):
                checklist.append({
                    "rule_id": "R6",
                    "severity": "error",
                    "title": f"{PREAPPROVAL} · {title}",
                    "detail": "기기를 사기 전에 건강보험공단의 승인을 받으세요.",
                })
            if is_low_income and dev.get("inferred_low_income_zero_copay"):
                checklist.append({
                    "rule_id": "R5",
                    "severity": "success",
                    "title": f"{ZERO_COPAY} · {title}",
                    "detail": "기초생활수급자·차상위계층에 해당하면 담당 기관에 지원 여부를 물어보세요.",
                })
            for rid in dev.get("rule_ids", []):
                if rid in store.rules and rid not in seen_rule_ids:
                    seen_rule_ids.add(rid)
                    matched_rules.append(store.rules[rid])

    # Fallback NHIS benefit rules for primary + secondary disability types if none linked directly
    if not matched_rules:
        codes = [c for c in [dcode, *(normalize_disability_code(s) for s in (profile.get("secondary_disabilities") or []) if s)] if c]
        for code in codes:
            rules_res = get_nhis_benefit_rules(code)
            for rule in rules_res.get("rules") or []:
                if rule["rule_id"] not in seen_rule_ids:
                    seen_rule_ids.add(rule["rule_id"])
                    matched_rules.append(rule)
                if len(matched_rules) >= 3:
                    break
            if len(matched_rules) >= 3:
                break

    for rule in matched_rules[:3]:
        procedure, _, documents = (rule.get("purchase_procedure") or "").partition("※")
        purchase = policy_detail(procedure)
        inspect = policy_detail(rule.get("inspection_detail"))
        lines = [f"기기를 사기 전: {purchase}"] if purchase else []
        if documents.strip():
            lines.append(f"준비할 서류: {policy_detail(documents)}")
        if inspect:
            lines.append(f"기기를 받은 뒤: {inspect}")
        checklist.append({
            "rule_id": rule["rule_id"],
            "severity": "info",
            "title": f"건강보험에서 확인할 일 · {rule['korean_name']}",
            "detail": "\n".join(lines) or "필요한 서류는 건강보험공단에 물어보세요.",
        })

    # 4. Policy RAG citations from final_policy_chunks.jsonl
    rag_res = search_policy_chunks(query=" ".join(search_terms[:6]), disability_query=dcode, top_k=5)
    citations = [citation_for_display(ch) for ch in rag_res.get("chunks", [])]

    return {
        "active_agent": "policy_grounder",
        "next_agent": "END",
        "policy_checklist": checklist,
        "policy_citations": citations,
        "assistant_reply": "모의 이용계획서를 만들었어요. 지원받기 전에 확인할 일도 함께 담았어요.",
        "agent_trace": [
            make_trace(
                agent="policy_grounder",
                decision=f"최종 이용계획 정책 검증 완료 (체크리스트 {len(checklist)}건, 정책 출처 {len(citations)}건)",
                handoff_to="END",
                ontology_applied=[item["rule_id"] for item in checklist],
                details={"checklist_count": len(checklist), "citation_count": len(citations)},
            )
        ],
    }
