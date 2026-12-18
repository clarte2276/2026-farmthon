"""Singleton in-memory store for data/final_ontology.ttl & data/final_policy_chunks.jsonl."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agent.config import resolve_project_path

DISABILITY_ALIASES: Dict[str, str] = {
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
    "장루": "D11", "요루": "D11", "장루요루": "D11", "장루·요루": "D11",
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


def _split_sido_sigungu(korean_name: str) -> Tuple[str, str]:
    parts = (korean_name or "").strip().split(None, 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return korean_name, korean_name


class PlanableOntologyStore:
    """In-memory indexed store parsed directly from final_ontology.ttl and final_policy_chunks.jsonl."""

    def __init__(
        self,
        ttl_path: Optional[Path] = None,
        policy_path: Optional[Path] = None,
        schema_path: Optional[Path] = None,
    ):
        self.ttl_path = ttl_path or resolve_project_path("ONTOLOGY_TTL_PATH", "./data/final_ontology.ttl")
        self.policy_path = policy_path or resolve_project_path("POLICY_CHUNKS_PATH", "./data/final_policy_chunks.jsonl")
        self.schema_path = schema_path or resolve_project_path("ONTOLOGY_SCHEMA_PATH", "./data/final_ontology_schema.ttl")

        self.regions: Dict[str, Dict[str, Any]] = {}
        self.disabilities: Dict[str, Dict[str, Any]] = {}
        self.devices: List[Dict[str, Any]] = []
        self.devices_by_id: Dict[str, Dict[str, Any]] = {}
        self.services: List[Dict[str, Any]] = []
        self.services_by_id: Dict[str, Dict[str, Any]] = {}
        self.rules: Dict[str, Dict[str, Any]] = {}
        self.poi_clusters: Dict[str, Dict[str, Any]] = {}
        self.policy_chunks: List[Dict[str, Any]] = []
        self.schema_text: str = ""

        self._load_ttl(self.ttl_path)
        self._load_policy_chunks(self.policy_path)
        if self.schema_path.exists():
            self.schema_text = self.schema_path.read_text(encoding="utf-8")

    def _load_ttl(self, ttl_path: Path) -> None:
        if not ttl_path.exists():
            raise FileNotFoundError(f"온톨로지 TTL 파일을 찾을 수 없습니다: {ttl_path}")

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
                sido, sigungu = _split_sido_sigungu(ko)
                self.regions[code] = {
                    "id": iri_id,
                    "sigungu_code": code,
                    "korean_name": ko,
                    "sido": sido,
                    "sigungu": sigungu,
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
                device_id = get_str("deviceId")
                item = {
                    "id": iri_id,
                    "device_id": device_id,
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
                    "inferred_high_cost_preapproval": (
                        cls_name == "NHISInsuredDevice" and price is not None and price >= 1_000_000
                    ),
                }
                self.devices.append(item)
                if device_id:
                    self.devices_by_id[device_id] = item
            elif cls_name == "WelfareService":
                dcodes = [d.replace("Disability_", "") for d in get_refs("targetsDisability")]
                service_id = get_str("serviceId")
                svc = {
                    "id": iri_id,
                    "service_id": service_id,
                    "korean_name": ko,
                    "domain": get_str("serviceDomain"),
                    "ministry_or_org": get_str("ministryOrOrgKo"),
                    "summary": get_str("serviceSummaryKo"),
                    "is_disability_related": bool(get_bool("isDisabilityRelated")),
                    "disability_codes": dcodes,
                }
                self.services.append(svc)
                if service_id:
                    self.services_by_id[service_id] = svc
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
            raise FileNotFoundError(f"정책 청크 JSONL 파일을 찾을 수 없습니다: {policy_path}")
        with policy_path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    self.policy_chunks.append(json.loads(line))

    def stats(self) -> Dict[str, int]:
        return {
            "regions": len(self.regions),
            "pilot_regions_r1": sum(1 for r in self.regions.values() if r["is_personal_budget_pilot_2026"]),
            "disabilities": len(self.disabilities),
            "coverage_gap_types_r7": sum(1 for d in self.disabilities.values() if d["is_nhis_coverage_gap"]),
            "devices": len(self.devices),
            "inspection_devices_r4": sum(1 for d in self.devices if d["inferred_inspection_required"]),
            "low_income_zero_devices_r5": sum(1 for d in self.devices if d["inferred_low_income_zero_copay"]),
            "high_cost_preapproval_r6": sum(1 for d in self.devices if d["inferred_high_cost_preapproval"]),
            "services": len(self.services),
            "rules": len(self.rules),
            "poi_clusters": len(self.poi_clusters),
            "policy_chunks": len(self.policy_chunks),
            "total_individuals": (
                len(self.regions)
                + len(self.disabilities)
                + len(self.devices)
                + len(self.services)
                + len(self.rules)
                + len(self.poi_clusters)
            ),
        }


_STORE: Optional[PlanableOntologyStore] = None


def get_ontology_store() -> PlanableOntologyStore:
    global _STORE
    if _STORE is None:
        _STORE = PlanableOntologyStore()
    return _STORE
