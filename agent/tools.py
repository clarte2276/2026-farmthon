"""Ontology & Policy RAG tools + Personal Budget calculation tool for LangGraph."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from agent.ontology_store import get_ontology_store, normalize_disability_code


def lookup_region_profile(region_query: str) -> Dict[str, Any]:
    """시군구명(예: '제주시', '관악구') 또는 5자리 시군구코드로 지역 시범사업(R1)·등급(R2/R3)·무장애 POI 클러스터를 조회합니다."""
    store = get_ontology_store()
    q = (region_query or "").strip()
    if not q:
        return {"found": False, "message": "지역명을 입력해 주세요."}

    matched = store.regions.get(q)
    if matched is None:
        for r in store.regions.values():
            if r["korean_name"] == q or r["sigungu"] == q or r["korean_name"].endswith(q):
                matched = r
                break
    if matched is None:
        for r in store.regions.values():
            if q in r["korean_name"]:
                matched = r
                break

    if not matched:
        return {"found": False, "query": q, "message": f"'{q}'에 해당하는 시군구를 찾지 못했습니다."}

    pois = [store.poi_clusters[pid] for pid in matched["poi_cluster_ids"] if pid in store.poi_clusters]
    inferred: List[str] = []
    if matched["is_personal_budget_pilot_2026"]:
        inferred.append("PersonalBudgetPilotRegion (R1)")
    if matched["infra_gap_grade"] == "A_Excellent":
        inferred.append("HighLivabilityRegion (R2)")
    if matched["infra_gap_grade"] == "C_Moderate":
        inferred.append("ModerateGapRegion (R3)")

    return {
        "found": True,
        "region": {k: v for k, v in matched.items() if k != "poi_cluster_ids"},
        "inferred_classes": inferred,
        "accessibility_poi_clusters": pois,
    }


def check_coverage_gap(disability_query: str = "") -> Dict[str, Any]:
    """장애유형별 건보·고용공단·복지부 보조기기 지원 현황과 HermiT R7 건보 급여 사각지대 여부를 진단합니다."""
    store = get_ontology_store()
    if disability_query:
        code = normalize_disability_code(disability_query)
        item = store.disabilities.get(code)
        if not item:
            return {"found": False, "query": disability_query}
        return {"found": True, "disability": item}

    gaps = [d for d in store.disabilities.values() if d["is_nhis_coverage_gap"]]
    return {
        "total_disability_types": len(store.disabilities),
        "coverage_gap_count": len(gaps),
        "coverage_gap_types": sorted(gaps, key=lambda x: x["disability_code"]),
    }


def search_assistive_devices(
    disability_query: str,
    income_bracket: str = "general",
    only_inspection_required: bool = False,
    only_high_cost_preapproval: bool = False,
    limit: int = 10,
) -> Dict[str, Any]:
    """장애유형과 소득계층 기준으로 맞춤 보조기기와 R4(검수필수)·R5(저소득 0원)·R6(고가 사전승인) 경고를 조회합니다."""
    store = get_ontology_store()
    code = normalize_disability_code(disability_query)
    # D99(발달장애) encompasses intellectual(D13) & autism(D14) in statutory taxonomy
    target_codes = {"D99", "D13", "D14"} if code == "D99" else {code}
    items = [d for d in store.devices if any(c in d["eligible_disability_codes"] for c in target_codes)]

    if only_inspection_required:
        items = [d for d in items if d["inferred_inspection_required"]]
    if only_high_cost_preapproval:
        items = [d for d in items if d["inferred_high_cost_preapproval"]]

    is_low = income_bracket.lower() in (
        "low",
        "low_income",
        "basic_livelihood",
        "near_poverty",
        "기초수급",
        "차상위",
        "저소득",
    )
    def _has_korean_name(dev: Dict[str, Any]) -> bool:
        base = re.sub(r"\([^)]*\d{4}[^)]*\)", "", dev.get("korean_name") or "")
        return len(re.findall(r"[가-힣]", base)) >= 2

    def _has_clear_category(dev: Dict[str, Any]) -> bool:
        cat = (dev.get("category_ko") or "").strip()
        return bool(cat and cat != "상용(신규)")

    if is_low:
        items.sort(
            key=lambda x: (
                0 if x["inferred_low_income_zero_copay"] else 1,
                0 if _has_korean_name(x) else 1,
                0 if _has_clear_category(x) else 1,
                0 if x["subclass"] == "NHISInsuredDevice" else (1 if x["subclass"] == "MOHWGrantDevice" else 2),
                -(x["price_krw"] or 0),
            )
        )
    else:
        items.sort(
            key=lambda x: (
                0 if _has_korean_name(x) else 1,
                0 if _has_clear_category(x) else 1,
                0 if x["subclass"] == "NHISInsuredDevice" else (1 if x["subclass"] == "MOHWGrantDevice" else 2),
                -(x["price_krw"] or 0),
            )
        )

    top_devices: List[Dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for d in items:
        key = (d["subclass"], d["korean_name"])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        top_devices.append(d)
        if len(top_devices) >= limit:
            break

    return {
        "disability_code": code,
        "income_bracket": "low_income" if is_low else "general",
        "total_matched": len(items),
        "summary_flags": {
            "inspection_required_count_R4": sum(1 for x in items if x["inferred_inspection_required"]),
            "low_income_zero_copay_count_R5": sum(1 for x in items if x["inferred_low_income_zero_copay"]),
            "high_cost_nhis_preapproval_count_R6": sum(1 for x in items if x["inferred_high_cost_preapproval"]),
        },
        "top_devices": top_devices,
    }


def search_welfare_services(disability_query: str, domain: str = "", limit: int = 10) -> Dict[str, Any]:
    """장애유형 및 복지 분야 기준으로 장애인 복지서비스를 검색합니다."""
    store = get_ontology_store()
    code = normalize_disability_code(disability_query)
    target_codes = {"D99", "D13", "D14"} if code == "D99" else {code}
    matched = [
        s
        for s in store.services
        if (any(c in s["disability_codes"] for c in target_codes) or "D00" in s["disability_codes"])
        and (not domain or domain.lower() in s["domain"].lower())
    ]
    matched.sort(
        key=lambda x: (
            0 if code in x["disability_codes"] else (1 if any(c in x["disability_codes"] for c in target_codes) else 2),
            0 if x["is_disability_related"] else 1,
        )
    )
    return {
        "disability_code": code,
        "total_matched": len(matched),
        "top_services": matched[:limit],
    }


def get_nhis_benefit_rules(disability_query: str = "") -> Dict[str, Any]:
    """국민건강보험공단 장애인보조기기 지급·처방·검수 규칙(16종)을 조회합니다."""
    store = get_ontology_store()
    if not disability_query:
        return {"total_rules": len(store.rules), "rules": list(store.rules.values())}
    code = normalize_disability_code(disability_query)
    matched = [r for r in store.rules.values() if code in r["disability_codes"]]
    return {"disability_code": code, "total_matched": len(matched), "rules": matched}


def search_policy_chunks(query: str, disability_query: str = "", top_k: int = 5) -> Dict[str, Any]:
    """정책·지침 원문 청크(1,628건)에서 관련 법령·절차 근거를 검색합니다."""
    store = get_ontology_store()
    code = normalize_disability_code(disability_query) if disability_query else ""
    tokens = [t.strip().lower() for t in re.split(r"[\s,·/]+", query or "") if len(t.strip()) >= 2]

    scored = []
    for ch in store.policy_chunks:
        score = 0
        if code and (code in ch.get("disability_codes", []) or "D00" in ch.get("disability_codes", [])):
            score += 3
        hay = (
            ch.get("program_name", "") + " " + ch.get("section_title", "") + " " + ch.get("content", "")
        ).lower()
        for tok in tokens:
            if tok in hay:
                score += 2
        if score > 0:
            scored.append((score, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    return {
        "query": query,
        "disability_code": code,
        "total_candidates": len(scored),
        "chunks": [c for _, c in scored[:top_k]],
    }


def get_target_budget(budget: Dict[str, Any]) -> int:
    target = budget.get("target_budget")
    return int(target if target is not None else budget.get("total_limit") or 0)


def calculate_personal_budget(
    monthly_voucher_total: int,
    conversion_ratio: int = 20,
    months: int = 6,
    target_budget: int | None = None,
    item_costs: List[Dict[str, int]] | None = None,
) -> Dict[str, Any]:
    """월 바우처 합계·전환비율(10~20%)·개월 수로 개인예산 한도와 항목 총액 초과 여부를 검증합니다."""
    ratio = max(10, min(20, int(conversion_ratio)))
    months = max(1, int(months))
    monthly_limit = monthly_voucher_total * ratio // 100
    total_limit = monthly_limit * months
    effective_target = total_limit if target_budget is None else max(0, min(target_budget, total_limit))

    used_total = 0
    if item_costs:
        for it in item_costs:
            used_total += int(it.get("unit_price", 0)) * int(it.get("count", 0))

    remaining = effective_target - used_total
    return {
        "monthly_voucher_total": monthly_voucher_total,
        "conversion_ratio": ratio,
        "months": months,
        "monthly_limit": monthly_limit,
        "total_limit": total_limit,
        "target_budget": effective_target,
        "used_total": used_total,
        "remaining_budget": remaining,
        "is_within_budget": remaining >= 0,
        "overflow_amount": abs(remaining) if remaining < 0 else 0,
    }
