"""Step 01 Node: Validate user profile against OWL 2 Ontology (HermiT R1, R2, R3, R7, R8)."""

from __future__ import annotations

from typing import Any, Dict, List

from agent.nodes.supervisor import make_trace
from agent.ontology_store import normalize_disability_code
from agent.state import PlanableAgentState
from agent.tools import check_coverage_gap, lookup_region_profile


def profile_validator_node(state: PlanableAgentState) -> Dict[str, Any]:
    profile = dict(state.get("profile") or {})
    budget = dict(state.get("budget") or {})
    warnings: List[Dict[str, str]] = []
    inferred_rules: List[str] = []

    # 1. Region lookup (R1 Pilot, R2 Grade A, R3 Grade C, POI Clusters)
    region_query = (
        profile.get("sigungu_code")
        or (f"{profile.get('sido', '')} {profile.get('sigungu', '')}".strip())
        or profile.get("sigungu", "")
    )
    region_res = lookup_region_profile(region_query) if region_query else {"found": False}
    is_pilot_r1 = False
    infra_grade = ""
    poi_summary: Dict[str, int] = {
        "cluster_count": 0,
        "total_places": 0,
        "with_disabled_toilet": 0,
        "with_disabled_parking": 0,
        "with_elevator": 0,
        "with_wheelchair_access": 0,
    }

    if region_res.get("found"):
        reg = region_res["region"]
        is_pilot_r1 = bool(reg.get("is_personal_budget_pilot_2026"))
        infra_grade = reg.get("infra_gap_grade", "")
        inferred_rules.extend(region_res.get("inferred_classes", []))

        clusters = region_res.get("accessibility_poi_clusters", [])
        poi_summary["cluster_count"] = len(clusters)
        for c in clusters:
            poi_summary["total_places"] += c.get("total_places", 0)
            poi_summary["with_disabled_toilet"] += c.get("with_disabled_toilet", 0)
            poi_summary["with_disabled_parking"] += c.get("with_disabled_parking", 0)
            poi_summary["with_elevator"] += c.get("with_elevator", 0)
            poi_summary["with_wheelchair_access"] += c.get("with_wheelchair_access", 0)

        if infra_grade == "C_Moderate":
            warnings.append({
                "code": "R3_MODERATE_GAP",
                "level": "info",
                "title": "이동이 어렵다면 다른 방법도 있어요",
                "message": "이동을 도와주는 곳이나 집에서 참여할 수 있는 활동도 살펴볼게요.",
            })

    # 2. Disability & Coverage Gap lookup (R7)
    primary_raw = profile.get("primary_disability", "")
    primary_code = normalize_disability_code(primary_raw) if primary_raw else ""
    secondary_codes = [
        normalize_disability_code(d) for d in (profile.get("secondary_disabilities") or []) if d
    ]
    all_codes = [c for c in [primary_code, *secondary_codes] if c]

    coverage_gap_res = check_coverage_gap(primary_code) if primary_code else {"found": False}
    gap_types: List[Dict[str, Any]] = []
    for code in all_codes:
        res = check_coverage_gap(code)
        if res.get("found") and res["disability"].get("is_nhis_coverage_gap"):
            gap_types.append(res["disability"])

    if gap_types:
        inferred_rules.append("CoverageGapDisabilityType (R7)")
        names = ", ".join(d["korean_name"] for d in gap_types)
        warnings.append({
            "code": "R7_COVERAGE_GAP",
            "level": "warning",
            "title": "이 장애유형은 건강보험 보조기기 지원이 없어요",
            "message": f"{names}은(는) 한국장애인고용공단이나 보건복지부의 보조기기 지원을 알아보세요.",
        })

    # 3. Pilot Region Beneficiary inference (R8)
    vouchers = budget.get("vouchers") or []
    has_selected_voucher = any(v.get("selected", True) for v in vouchers)
    is_pilot_beneficiary_r8 = bool(is_pilot_r1 and (has_selected_voucher or bool(primary_code)))
    if is_pilot_beneficiary_r8:
        inferred_rules.append("PilotRegionBeneficiary (R8)")

    # 4. Voucher overlap / official notice warnings
    v_ids = {v.get("id") for v in vouchers if v.get("selected", True)}
    for v in vouchers:
        if not v.get("selected", True):
            continue
        if v.get("id") == "day" and v.get("option") == "확장형" and "activity" in v_ids:
            warnings.append({
                "code": "VOUCHER_DAY_DEDUCTION",
                "level": "warning",
                "title": "활동지원 22시간 차감 안내",
                "message": "주간활동 확장형과 활동지원서비스를 함께 이용하면 활동지원 월 22시간이 차감돼요.",
            })
        if v.get("id") == "activity" and str(v.get("option")) in ("14", "15구간", "15"):
            warnings.append({
                "code": "VOUCHER_ACT_15_DIFF",
                "level": "info",
                "title": "활동지원 15구간 금액 확인 안내",
                "message": "활동지원 15구간은 공식 출처에 따라 1,040,000원 / 1,004,000원 차이가 있어 통지서 금액 확인이 필요해요.",
            })

    # Deduplicate inferred rules while keeping order
    inferred_rules = list(dict.fromkeys(inferred_rules))

    existing_ctx = dict(state.get("ontology_context") or {})
    existing_ctx.update({
        "region_profile": region_res,
        "coverage_gap": coverage_gap_res,
        "coverage_gap_disabilities": gap_types,
        "inferred_rules": inferred_rules,
        "is_pilot_2026_r1": is_pilot_r1,
        "infra_gap_grade": infra_grade,
        "is_pilot_beneficiary_r8": is_pilot_beneficiary_r8,
        "r8_has_voucher": has_selected_voucher,
        "poi_summary": poi_summary,
    })

    # Friendly summary reply
    parts: List[str] = []
    if region_res.get("found"):
        reg = region_res["region"]
        pilot_msg = "2026 개인예산제 시범지역이에요." if is_pilot_r1 else "시범지역은 아니지만 모의계획을 미리 세워 볼 수 있어요."
        parts.append(f"{reg['korean_name']} 정보를 확인했어요. {pilot_msg}")
    if gap_types:
        parts.append("건강보험 보조기기 지원이 없어서 다른 지원 제도를 살펴볼게요.")

    return {
        "active_agent": "profile_validator",
        "next_agent": "END",
        "ontology_context": existing_ctx,
        "warnings": warnings,
        "assistant_reply": " ".join(parts) if parts else "이용자 정보를 확인했어요.",
        "agent_trace": [
            make_trace(
                agent="profile_validator",
                decision=f"지역·장애유형 온톨로지 검증 완료 (추론 규칙 {len(inferred_rules)}건, 경고 {len(warnings)}건)",
                handoff_to="END",
                ontology_applied=inferred_rules,
                details={
                    "is_pilot_2026_r1": is_pilot_r1,
                    "infra_gap_grade": infra_grade,
                    "coverage_gap_count": len(gap_types),
                    "warning_codes": [w["code"] for w in warnings],
                },
            )
        ],
    }
