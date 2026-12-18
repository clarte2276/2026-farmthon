#!/usr/bin/env python3
"""
final_ontology_tools.py
Farmington Final OWL 2 Ontology + Policy RAG Toolset for LangGraph / LangChain.

Features:
- Loads `final_ontology.ttl` (3,181 individuals, 3,265 edges, 8 HermiT-equivalent rules)
  and `final_policy_chunks.jsonl` (1,628 policy chunks) once into memory (singleton store).
- Zero mandatory heavy dependencies to run basic queries (fast native Turtle parser),
  and automatically exposes LangChain `@tool` wrappers when `langchain_core` is installed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
TTL_PATH = BASE_DIR / "final_ontology.ttl"
POLICY_JSONL_PATH = BASE_DIR / "final_policy_chunks.jsonl"

DISABILITY_ALIASES = {
    "전체": "D00", "일반": "D00",
    "지체": "D01", "지체장애": "D01",
    "뇌병변": "D02", "뇌병변장애": "D02",
    "시각": "D03", "시각장애": "D03",
    "청각": "D04", "청각장애": "D04",
    "언어": "D05", "언어장애": "D05",
    "안면": "D06", "안면장애": "D06",
    "신장": "D07", "신장장애": "D07",
    "심장": "D08", "심장장애": "D08",
    "간": "D09", "간장애": "D09",
    "호흡기": "D10", "호흡기장애": "D10",
    "장루": "D11", "요루": "D11", "장루요루": "D11",
    "뇌전증": "D12", "뇌전증장애": "D12",
    "지적": "D13", "지적장애": "D13",
    "자폐": "D14", "자폐성": "D14", "자폐성장애": "D14",
    "정신": "D15", "정신장애": "D15",
    "발달": "D99", "발달장애": "D99",
}


def normalize_disability_code(query: str) -> str:
    q = (query or "").strip().upper()
    if re.match(r"^D\d{2}$", q):
        return q
    for k, v in DISABILITY_ALIASES.items():
        if k in (query or ""):
            return v
    return q


class FarmingtonOntologyStore:
    """In-memory indexed store built directly from `final_ontology.ttl` and `final_policy_chunks.jsonl`."""

    def __init__(self, ttl_path: Path = TTL_PATH, policy_path: Path = POLICY_JSONL_PATH):
        self.regions: Dict[str, Dict[str, Any]] = {}
        self.disabilities: Dict[str, Dict[str, Any]] = {}
        self.devices: List[Dict[str, Any]] = []
        self.services: List[Dict[str, Any]] = []
        self.rules: Dict[str, Dict[str, Any]] = {}
        self.poi_clusters: Dict[str, Dict[str, Any]] = {}
        self.policy_chunks: List[Dict[str, Any]] = []

        self._load_ttl(ttl_path)
        self._load_policy_chunks(policy_path)

    def _load_ttl(self, ttl_path: Path) -> None:
        text = ttl_path.read_text(encoding="utf-8")
        blocks = re.split(r"\n\s*\n", text)

        for b in blocks:
            lines = [l for l in b.splitlines() if not l.strip().startswith("#") and l.strip()]
            clean = "\n".join(lines)
            if not clean or "owl:NamedIndividual" not in clean:
                continue

            m_head = re.match(r"^fw:(\S+)\s+a\s+owl:NamedIndividual,\s+fw:(\w+)", clean)
            if not m_head:
                continue
            iri_id, cls_name = m_head.group(1), m_head.group(2)

            def get_str(pred: str) -> str:
                m = re.search(rf'fw:{pred}\s+"((?:\\.|[^"\\])*)"', clean)
                return m.group(1).replace('\\"', '"') if m else ""

            def get_int(pred: str) -> Optional[int]:
                m = re.search(rf"fw:{pred}\s+(-?\d+)(?:\s*[;\.])", clean)
                return int(m.group(1)) if m else None

            def get_float(pred: str) -> Optional[float]:
                m = re.search(rf"fw:{pred}\s+(-?\d+(?:\.\d+)?)(?:\s*[;\.])", clean)
                return float(m.group(1)) if m else None

            def get_bool(pred: str) -> Optional[bool]:
                m = re.search(rf"fw:{pred}\s+(true|false)(?:\s*[;\.])", clean)
                return (m.group(1) == "true") if m else None

            def get_refs(pred: str) -> List[str]:
                return re.findall(rf"fw:{pred}\s+fw:(\S+)", clean)

            ko = get_str("koreanName")

            if cls_name == "Region":
                code = get_str("sigunguCode")
                self.regions[code] = {
                    "id": iri_id,
                    "sigungu_code": code,
                    "korean_name": ko,
                    "sido_en": get_str("sidoNameEn"),
                    "is_personal_budget_pilot_2026": bool(get_bool("isPersonalBudgetPilot2026")),
                    "infra_gap_grade": get_str("infraGapGrade"),
                    "composite_livability_index": get_float("compositeLivabilityIndex"),
                    "total_welfare_facilities": get_int("totalWelfareFacilities") or 0,
                    "barrier_free_tour_count": get_int("barrierFreeTourCount") or 0,
                    "disabled_toilet_count": get_int("disabledToiletCount") or 0,
                    "disabled_parking_count": get_int("disabledParkingCount") or 0,
                    "poi_cluster_ids": get_refs("hasAccessibilityCluster"),
                }
            elif cls_name == "AccessibilityPOICluster":
                self.poi_clusters[iri_id] = {
                    "id": iri_id,
                    "korean_name": ko,
                    "place_type": get_str("poiPlaceType"),
                    "total_places": get_int("totalPlaces") or 0,
                    "with_disabled_toilet": get_int("withDisabledToilet") or 0,
                    "with_disabled_parking": get_int("withDisabledParking") or 0,
                    "with_elevator": get_int("withElevator") or 0,
                    "with_wheelchair_access": get_int("withWheelchairAccess") or 0,
                    "with_braille_audio": get_int("withBrailleAudio") or 0,
                }
            elif cls_name == "DisabilityType":
                code = get_str("disabilityCode")
                nhis = get_int("nhisDeviceCount") or 0
                tot = get_int("totalEligibleDevices") or 0
                self.disabilities[code] = {
                    "id": iri_id,
                    "disability_code": code,
                    "korean_name": ko,
                    "major_category": get_str("majorCategory"),
                    "sub_category": get_str("subCategory"),
                    "mohw_grant_device_count": get_int("mohwGrantDeviceCount") or 0,
                    "kead_device_count": get_int("keadDeviceCount") or 0,
                    "nhis_device_count": nhis,
                    "total_eligible_devices": tot,
                    "welfare_service_count": get_int("welfareServiceCount") or 0,
                    "kead_support_cases": get_int("keadSupportCases") or 0,
                    "is_nhis_coverage_gap": (nhis == 0 and tot >= 1),
                }
            elif cls_name in ("AssistiveDevice", "MOHWGrantDevice", "KEADWorkDevice", "NHISInsuredDevice"):
                price = get_int("priceKRW")
                low_copay = get_int("estimatedCopayLowIncomeKRW")
                insp = bool(get_bool("inspectionRequired"))
                dcodes = [d.replace("Disability_", "") for d in get_refs("eligibleForDisability")]
                rule_ids = [r.replace("Rule_", "") for r in get_refs("governedByRule")]
                self.devices.append({
                    "id": iri_id,
                    "device_id": get_str("deviceId"),
                    "korean_name": ko,
                    "subclass": cls_name,
                    "source_program": get_str("sourceProgram"),
                    "category_ko": get_str("deviceCategoryKo"),
                    "vendor_name": get_str("vendorName"),
                    "price_krw": price,
                    "estimated_copay_general_krw": get_int("estimatedCopayGeneralKRW"),
                    "estimated_copay_low_income_krw": low_copay,
                    "eligible_disability_codes": dcodes,
                    "rule_ids": rule_ids,
                    # HermiT R4 / R5 / R6 inferred flags
                    "inferred_inspection_required": insp,
                    "inferred_low_income_zero_copay": (low_copay == 0),
                    "inferred_high_cost_preapproval": (cls_name == "NHISInsuredDevice" and price is not None and price >= 1000000),
                })
            elif cls_name == "WelfareService":
                dcodes = [d.replace("Disability_", "") for d in get_refs("targetsDisability")]
                self.services.append({
                    "id": iri_id,
                    "service_id": get_str("serviceId"),
                    "korean_name": ko,
                    "domain": get_str("serviceDomain"),
                    "ministry_or_org": get_str("ministryOrOrgKo"),
                    "summary": get_str("serviceSummaryKo"),
                    "is_disability_related": bool(get_bool("isDisabilityRelated")),
                    "disability_codes": dcodes,
                })
            elif cls_name == "BenefitRule":
                rid = get_str("ruleId")
                dcodes = [d.replace("Disability_", "") for d in get_refs("ruleAppliesToDisability")]
                self.rules[rid] = {
                    "id": iri_id,
                    "rule_id": rid,
                    "korean_name": ko,
                    "inspection_required": bool(get_bool("inspectionRequired")),
                    "purchase_procedure": get_str("purchaseProcedureKo"),
                    "inspection_detail": get_str("inspectionDetailKo"),
                    "disability_codes": dcodes,
                }

    def _load_policy_chunks(self, policy_path: Path) -> None:
        if not policy_path.exists():
            return
        with policy_path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    self.policy_chunks.append(json.loads(line))


_STORE: Optional[FarmingtonOntologyStore] = None


def get_store() -> FarmingtonOntologyStore:
    global _STORE
    if _STORE is None:
        _STORE = FarmingtonOntologyStore()
    return _STORE


# =========================================================================
# 6 Core Functions (Ready to bind as LangGraph Tools)
# =========================================================================

def lookup_region_profile(region_query: str) -> Dict[str, Any]:
    """시군구명(예: '제주시', '관악구', '서울 강남구') 또는 5자리 시군구코드로 지역 복지·개인예산제 시범 여부·무장애 POI 클러스터를 조회합니다."""
    store = get_store()
    q = (region_query or "").strip()
    if not q:
        return {"found": False, "message": "지역명을 입력해 주세요."}

    matched = None
    if q in store.regions:
        matched = store.regions[q]
    else:
        # Exact suffix match first, then substring match
        for r in store.regions.values():
            if r["korean_name"].endswith(q) or r["korean_name"] == q:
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
    return {
        "found": True,
        "region": {k: v for k, v in matched.items() if k != "poi_cluster_ids"},
        "inferred_classes": [
            c for c, cond in [
                ("PersonalBudgetPilotRegion (R1)", matched["is_personal_budget_pilot_2026"]),
                ("HighLivabilityRegion (R2)", matched["infra_gap_grade"] == "A_Excellent"),
                ("ModerateGapRegion (R3)", matched["infra_gap_grade"] == "C_Moderate"),
            ] if cond
        ],
        "accessibility_poi_clusters": pois,
    }


def check_coverage_gap(disability_query: str = "") -> Dict[str, Any]:
    """장애유형별 건보·고용공단·복지부 보조기기 지원 현황과 HermiT R7 건보 급여 사각지대(시각·언어·지적·자폐성) 여부를 진단합니다."""
    store = get_store()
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
    """장애유형과 소득계층(low_income/general) 기준으로 맞춤 보조기기와 R4(검수필수)·R5(저소득 0원)·R6(고가 사전승인) 경고를 조회합니다."""
    store = get_store()
    code = normalize_disability_code(disability_query)
    items = [d for d in store.devices if code in d["eligible_disability_codes"]]

    if only_inspection_required:
        items = [d for d in items if d["inferred_inspection_required"]]
    if only_high_cost_preapproval:
        items = [d for d in items if d["inferred_high_cost_preapproval"]]

    is_low = income_bracket.lower() in ("low", "low_income", "basic_livelihood", "near_poverty", "기초수급", "차상위", "저소득")
    if is_low:
        items.sort(key=lambda x: (0 if x["inferred_low_income_zero_copay"] else 1, -(x["price_krw"] or 0)))
    else:
        items.sort(key=lambda x: (0 if x["subclass"] == "NHISInsuredDevice" else 1, -(x["price_krw"] or 0)))

    total = len(items)
    insp_cnt = sum(1 for x in items if x["inferred_inspection_required"])
    preapp_cnt = sum(1 for x in items if x["inferred_high_cost_preapproval"])
    zero_cnt = sum(1 for x in items if x["inferred_low_income_zero_copay"])

    return {
        "disability_code": code,
        "income_bracket": "low_income" if is_low else "general",
        "total_matched": total,
        "summary_flags": {
            "inspection_required_count_R4": insp_cnt,
            "low_income_zero_copay_count_R5": zero_cnt,
            "high_cost_nhis_preapproval_count_R6": preapp_cnt,
        },
        "top_devices": items[:limit],
    }


def search_welfare_services(disability_query: str, domain: str = "", limit: int = 10) -> Dict[str, Any]:
    """장애유형 및 복지 분야 기준으로 장애인 복지서비스를 검색합니다."""
    store = get_store()
    code = normalize_disability_code(disability_query)
    matched = [
        s for s in store.services
        if (code in s["disability_codes"] or "D00" in s["disability_codes"])
        and (not domain or domain.lower() in s["domain"].lower())
    ]
    # Prioritize exact disability match over general D00
    matched.sort(key=lambda x: 0 if code in x["disability_codes"] else 1)
    return {
        "disability_code": code,
        "total_matched": len(matched),
        "top_services": matched[:limit],
    }


def get_nhis_benefit_rules(disability_query: str = "") -> Dict[str, Any]:
    """국민건강보험공단 장애인보조기기 지급·처방·검수 규칙(16종)을 조회합니다."""
    store = get_store()
    if not disability_query:
        return {"total_rules": len(store.rules), "rules": list(store.rules.values())}
    code = normalize_disability_code(disability_query)
    matched = [r for r in store.rules.values() if code in r["disability_codes"]]
    return {"disability_code": code, "total_matched": len(matched), "rules": matched}


def search_policy_chunks(query: str, disability_query: str = "", top_k: int = 5) -> Dict[str, Any]:
    """RAG용 정책·지침 원문 청크(1,628건)에서 관련 법령·절차 근거를 검색합니다. (추후 벡터DB 교체 가능)"""
    store = get_store()
    code = normalize_disability_code(disability_query) if disability_query else ""
    tokens = [t.strip().lower() for t in re.split(r"[\s,·/]+", query or "") if len(t.strip()) >= 2]

    scored = []
    for ch in store.policy_chunks:
        score = 0
        if code and (code in ch["disability_codes"] or "D00" in ch["disability_codes"]):
            score += 3
        hay = (ch["program_name"] + " " + ch["section_title"] + " " + ch["content"]).lower()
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


def get_langchain_tools():
    """Returns LangChain `@tool`-wrapped functions for `llm.bind_tools(...)` or LangGraph `ToolNode`."""
    from langchain_core.tools import tool

    return [
        tool(lookup_region_profile),
        tool(check_coverage_gap),
        tool(search_assistive_devices),
        tool(search_welfare_services),
        tool(get_nhis_benefit_rules),
        tool(search_policy_chunks),
    ]
