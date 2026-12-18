"""Step 06 Node: Ground finalized plan with BenefitRules (16) and Policy RAG citations."""

from __future__ import annotations

from typing import Any, Dict, List

from agent.ontology_store import get_ontology_store, normalize_disability_code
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
            "title": "2026 개인예산제 시범지역 수급자(R1 · R8)",
            "detail": "거주 지역이 2026년 개인예산제 시범지역이에요. 읍·면·동 행정복지센터 또는 담당 복지관에서 개인예산 이용계획 수립 상담을 받을 수 있어요.",
        })
    else:
        checklist.append({
            "rule_id": "R1_INFO",
            "severity": "info",
            "title": "모의계획 체험 안내",
            "detail": "현재 거주 지역은 2026 시범지역 외 지역이에요. 담당 복지관 상담 시 희망 활동 참고 자료로 활용해 보세요.",
        })

    # 2. R7 Coverage gap notice
    if onto_ctx.get("coverage_gap_disabilities"):
        checklist.append({
            "rule_id": "R7",
            "severity": "warning",
            "title": "건강보험 보조기기 급여 사각지대 대체 채널 안내(R7)",
            "detail": "선택하신 장애유형은 건보 보조기기 급여 대상이 0건이에요. 한국장애인고용공단(근로지원) 또는 보건복지부 장애인보조기기 교부사업 채널을 우선 활용하세요.",
        })

    # 3. Inspect active plan items for R4, R5, R6 & BenefitRule(16)
    seen_rule_ids = set()
    for it in active_plan.get("items", []):
        if int(it.get("count", 0)) <= 0:
            continue
        title = it.get("title", "")
        search_terms.append(title)
        badges = it.get("ontology_badges") or []

        cand_id = it.get("candidate_id", "")
        dev = None
        if it.get("source_type") == "assistive_device" and cand_id.startswith("dev_"):
            dev = store.devices_by_id.get(cand_id.replace("dev_", "", 1))

        if dev:
            if dev.get("inferred_inspection_required") or any("R4" in b for b in badges):
                checklist.append({
                    "rule_id": "R4",
                    "severity": "warning",
                    "title": f"[R4 검수필수] {title}",
                    "detail": "구입 후 전문의의 보조기기 검수확인서를 반드시 발급받아 공단에 제출해야 급여비를 받을 수 있어요.",
                })
            if dev.get("inferred_high_cost_preapproval") or any("R6" in b for b in badges):
                checklist.append({
                    "rule_id": "R6",
                    "severity": "error",
                    "title": f"[R6 사전승인 필수] {title}",
                    "detail": "100만 원 이상 고가 건강보험 보조기기예요. 구입 전 반드시 국민건강보험공단 지사의 사전승인을 먼저 받으세요.",
                })
            if is_low_income and (dev.get("inferred_low_income_zero_copay") or any("R5" in b for b in badges)):
                checklist.append({
                    "rule_id": "R5",
                    "severity": "success",
                    "title": f"[R5 저소득 0원] {title}",
                    "detail": "기초생활수급자·차상위계층 기준으로 본인부담금 0원 지원이 가능한 품목이에요.",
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
        checklist.append({
            "rule_id": rule["rule_id"],
            "severity": "info",
            "title": f"건보 지급규칙 · {rule['korean_name']}",
            "detail": f"{rule['purchase_procedure']} / 검수: {rule['inspection_detail']}",
        })

    # 4. Policy RAG citations from final_policy_chunks.jsonl
    rag_res = search_policy_chunks(query=" ".join(search_terms[:6]), disability_query=dcode, top_k=5)
    citations = [
        {
            "chunk_id": ch.get("chunk_id"),
            "program_name": ch.get("program_name"),
            "source_file": ch.get("source_file"),
            "page_num": ch.get("page_num"),
            "section_title": ch.get("section_title"),
            "excerpt": (ch.get("content") or "")[:260],
        }
        for ch in rag_res.get("chunks", [])
    ]

    return {
        "policy_checklist": checklist,
        "policy_citations": citations,
        "assistant_reply": "최종 모의 이용계획서에 온톨로지 규정 체크리스트와 정책 원문 근거를 모두 부착했어요.",
    }
