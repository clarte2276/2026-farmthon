"""Development-only, session-scoped observations of real LangGraph runs.

No extra model calls, persisted transcripts, or simulated execution events.
The existing LangSmith callbacks remain attached by LangChain itself.
"""

from __future__ import annotations

import time
from collections import Counter, OrderedDict, deque
from threading import RLock
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from agent.nodes.supervisor import AGENT_ROLES
from agent.ontology_store import get_ontology_store, normalize_disability_code

_LOCK = RLock()
_HISTORY: OrderedDict[str, tuple[int, deque[dict[str, Any]]]] = OrderedDict()
_MAX_SESSIONS = 32
_MAX_EVENTS = 400

# Include only compact, useful evidence from the structured handoff. Never
# serialize full state, raw chat history, prompts, credentials or model output.
_DETAIL_KEYS = {
    "stage", "is_pilot_2026_r1", "infra_gap_grade", "coverage_gap_count",
    "warning_codes", "turn", "keywords", "response_source", "source",
    "disability_code", "devices_found", "services_found", "policy_chunks",
    "candidate_ids", "added_ids", "revision", "required_ids",
    "missing_evidence_ids", "unavailable_device_terms", "model_required_ids",
    "requested_candidate_ids", "matched_policy_ids", "selected_count",
    "plan_count", "changed_indices", "added", "target_budget", "max_overflow",
    "retry_count", "checklist_count", "citation_count", "chat_turns",
    "policy_documents", "device_rules",
}

_INCOME_LABELS = {
    "basic_livelihood": "기초생활수급자",
    "near_poverty": "차상위계층",
    "low_income": "저소득",
    "general": "일반",
}
_INFRA_LABELS = {
    "A_Excellent": "우수 (A등급)",
    "B_Good": "양호 (B등급)",
    "C_Moderate": "보완 필요 (C등급)",
}
_SUBCLASS_LABELS = {
    "NHISInsuredDevice": "건보 급여",
    "KEADWorkDevice": "고용공단",
    "MOHWGrantDevice": "복지부 교부",
    "AssistiveDevice": "보조기기",
}
_POI_LABELS = {
    "Public_Restroom": "공중화장실",
    "BarrierFree_Tourism": "무장애 관광지",
    "Elevator_Building": "승강기 건물",
    "Parking_Facility": "장애인 주차장",
}
_DOMAIN_LABELS = {
    "Assistive_Devices": "보조기기",
    "Care_and_ActivitySupport": "돌봄·활동지원",
    "Education_Culture_Leisure": "교육·문화·여가",
    "Employment_and_Independence": "취업·자립",
    "Housing_and_Mobility": "주거·이동",
    "Income_and_LivingSupport": "소득·생활지원",
    "Medical_and_Rehabilitation": "의료·재활",
    "Other_Welfare": "기타 복지",
}
_MAJOR_LABELS = {
    "External Physical": "신체 외부 장애",
    "Internal Organ": "내부 기관 장애",
    "Mental": "정신·발달 장애",
    "General": "장애인 공통",
}
_LOW_INCOME_KEYS = {"low", "low_income", "basic_livelihood", "near_poverty", "기초수급", "차상위", "저소득"}
_ONTOLOGY_NODES = {
    "profile_validator",
    "ontology_enricher",
    "candidate_recommender",
    "candidate_policy_retriever",
    "policy_grounder",
    "counselor_analyst",
}


def _compact(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:180]
    if depth >= 2:
        return None
    if isinstance(value, (list, tuple)):
        return [_compact(item, depth + 1) for item in value[:12]]
    if isinstance(value, dict):
        return {str(k)[:80]: _compact(v, depth + 1) for k, v in list(value.items())[:12]}
    return None


def _record(session: str, event: dict[str, Any]) -> None:
    with _LOCK:
        seq, history = _HISTORY.get(session, (0, deque(maxlen=_MAX_EVENTS)))
        seq += 1
        history.append({"seq": seq, "timestamp": round(time.time() * 1000), **event})
        _HISTORY[session] = (seq, history)
        _HISTORY.move_to_end(session)
        while len(_HISTORY) > _MAX_SESSIONS:
            _HISTORY.popitem(last=False)


def read_events(session: str, after: int) -> tuple[int, list[dict[str, Any]]]:
    with _LOCK:
        seq, history = _HISTORY.get(session, (0, ()))
        # A restarted backend has a new in-memory sequence.
        if after > seq:
            after = 0
        return seq, [dict(event) for event in history if event["seq"] > after]


def _safe_node_context(node: str, inputs: Any) -> dict[str, Any]:
    """Capture only non-PII ontology lookup keys from node input state."""
    if node not in _ONTOLOGY_NODES or not isinstance(inputs, dict):
        return {}
    profile = inputs.get("profile") if isinstance(inputs.get("profile"), dict) else {}
    vision = inputs.get("vision_summary") if isinstance(inputs.get("vision_summary"), dict) else {}
    ctx: dict[str, Any] = {
        "sigungu_code": str(profile.get("sigungu_code") or "")[:20],
        "region_text": f"{profile.get('sido') or ''} {profile.get('sigungu') or ''}".strip()[:60],
        "primary_disability": str(profile.get("primary_disability") or "")[:30],
        "secondary_disabilities": [str(c)[:30] for c in (profile.get("secondary_disabilities") or [])[:5] if c],
        "income_bracket": str(profile.get("income_bracket") or "general")[:30],
        "keywords": [str(k)[:40] for k in (vision.get("keywords") or [])[:8] if k],
    }
    if node == "candidate_policy_retriever":
        pool = inputs.get("candidate_pool") or []
        ctx["pool_by_id"] = {
            str(c["id"]): {
                "title": str(c.get("title") or "")[:100],
                "source_type": str(c.get("source_type") or "")[:30],
                "device_id": c.get("device_id"),
                "service_id": c.get("service_id"),
                "category": str(c.get("category") or "")[:40],
            }
            for c in pool if isinstance(c, dict) and c.get("id")
        }
    elif node == "policy_grounder":
        plans = inputs.get("plans") or []
        idx = int(inputs.get("active_plan_index") or 0)
        plan = plans[idx] if isinstance(plans, list) and 0 <= idx < len(plans) and isinstance(plans[idx], dict) else {}
        ctx["active_items"] = [
            {
                "candidate_id": str(it.get("candidate_id") or "")[:80],
                "title": str(it.get("title") or "")[:100],
                "source_type": str(it.get("source_type") or "")[:30],
                "count": int(it.get("count") or 0),
            }
            for it in (plan.get("items") or [])[:12]
            if isinstance(it, dict) and int(it.get("count") or 0) > 0
        ]
        onto = inputs.get("ontology_context") if isinstance(inputs.get("ontology_context"), dict) else {}
        ctx["is_pilot_2026_r1"] = bool(onto.get("is_pilot_2026_r1"))
        ctx["has_r7_gap"] = bool(onto.get("coverage_gap_disabilities"))
    return ctx


def _rule(code: str, condition: str, label: str, count: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "condition": condition, "label": label}
    if count is not None:
        out["count"] = count
    return out


def _krw(amount: Any) -> str:
    return f"{amount:,}원" if isinstance(amount, int) else "가격 미정"


def _dis_label(code: str, store: Any) -> str:
    obj = store.disabilities.get(code)
    return obj["korean_name"] if obj else code


def _device_item(dev: dict[str, Any], is_low: bool, store: Any) -> dict[str, Any]:
    sub = _SUBCLASS_LABELS.get(str(dev.get("subclass") or ""), "보조기기")
    cat = str(dev.get("category_ko") or "").strip()
    price = dev.get("price_krw")
    copay = dev.get("estimated_copay_low_income_krw") if is_low else dev.get("estimated_copay_general_krw")
    copay_label = "저소득 본인부담" if is_low else "일반 본인부담"
    parts: list[str] = []
    if cat and cat != "상용(신규)" and cat != dev.get("korean_name"):
        parts.append(cat[:28])
    if isinstance(price, int):
        parts.append(f"정가 {_krw(price)}")
    if isinstance(copay, int):
        parts.append(f"{copay_label} {_krw(copay)}")
    tags: list[str] = []
    if dev.get("inferred_inspection_required"):
        tags.append("전문의 검수 필요")
    if dev.get("inferred_low_income_zero_copay"):
        tags.append("저소득 0원 지원")
    if dev.get("inferred_high_cost_preapproval"):
        tags.append("구입 전 사전승인")
    linked = [
        store.rules[rid]["korean_name"]
        for rid in (dev.get("rule_ids") or [])[:2]
        if rid in store.rules
    ]
    return {
        "id": sub,
        "name": str(dev.get("korean_name") or "")[:90],
        "meta": " · ".join(parts)[:140],
        "tags": tags,
        "linked": linked,
    }


def _rag_item(citation: dict[str, Any], store: Any) -> dict[str, Any]:
    cid = str(citation.get("chunk_id") or "")[:60]
    raw = store.policy_chunks_by_id.get(cid, {})
    program = str(citation.get("program_name") or raw.get("program_name") or "정책 안내")[:70]
    section = str(raw.get("section_title") or citation.get("section_title") or "").strip()[:60]
    name = f"{program} — {section}" if section and section not in program else program
    cat = str(raw.get("rule_category") or citation.get("rule_category") or "").strip()
    page = str(citation.get("page_num") or raw.get("page_num") or "").strip()
    summary = str(citation.get("summary") or citation.get("excerpt") or "").strip()[:100]
    meta_parts = [p for p in (cat, summary) if p]
    tags = [cid] if cid else []
    for code in (raw.get("disability_codes") or [])[:2]:
        if code:
            tags.append(_dis_label(str(code), store))
    return {
        "id": f"{page}쪽" if page else "정책원문",
        "name": name[:110],
        "meta": " · ".join(meta_parts)[:150],
        "tags": tags,
    }


def _poi_meta(cluster: dict[str, Any]) -> str:
    details = []
    for key, label in (
        ("with_disabled_toilet", "장애인 화장실"),
        ("with_disabled_parking", "장애인 주차"),
        ("with_elevator", "승강기"),
        ("with_wheelchair_access", "휠체어 접근"),
        ("with_braille_audio", "점자·음성안내"),
    ):
        val = int(cluster.get(key) or 0)
        if val > 0:
            details.append(f"{label} {val:,}곳")
    base = f"총 {int(cluster.get('total_places') or 0):,}곳"
    return f"{base} ({' · '.join(details)})" if details else base


def _query_summary(ctx: dict[str, Any], store: Any, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    query: dict[str, Any] = {}
    code = ctx.get("sigungu_code") or ""
    reg = store.regions.get(code) if code else None
    if reg:
        query["region"] = reg["korean_name"]
    elif ctx.get("region_text"):
        query["region"] = ctx["region_text"]
    primary = normalize_disability_code(ctx.get("primary_disability") or "") if ctx.get("primary_disability") else ""
    secs = [normalize_disability_code(c) for c in (ctx.get("secondary_disabilities") or []) if c]
    dis_labels = [_dis_label(c, store) for c in dict.fromkeys([c for c in [primary, *secs] if c])]
    if dis_labels:
        query["disability"] = " + ".join(dis_labels)
    income = ctx.get("income_bracket")
    if income:
        query["income"] = _INCOME_LABELS.get(income, income)
    if ctx.get("keywords"):
        query["keywords"] = list(ctx["keywords"][:6])
    if extra:
        query.update({k: v for k, v in extra.items() if v})
    return query


def _collect_triggered(steps: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    rules: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    active_layers: list[str] = []
    for step in steps:
        layer = step.get("id")
        if layer and layer not in active_layers:
            active_layers.append(layer)
        for rule in step.get("inferred_rules") or []:
            key = f"{rule['code']}:{rule.get('count', '')}"
            if key not in seen_codes:
                seen_codes.add(key)
                rules.append(rule)
    return rules, active_layers


def _ontology_trace(node: str, ctx: dict[str, Any], output: dict[str, Any], raw_details: dict[str, Any]) -> dict[str, Any] | None:
    if node not in _ONTOLOGY_NODES:
        return None
    store = get_ontology_store()
    steps: list[dict[str, Any]] = []
    query_extra: dict[str, Any] = {}

    if node == "profile_validator":
        onto = output.get("ontology_context") or {}
        reg_res = onto.get("region_profile") or {}
        reg = reg_res.get("region") if reg_res.get("found") else None
        reg_rules: list[dict[str, Any]] = []
        reg_items: list[dict[str, Any]] = []
        if reg:
            is_pilot = bool(reg.get("is_personal_budget_pilot_2026"))
            grade = reg.get("infra_gap_grade") or ""
            grade_ko = _INFRA_LABELS.get(grade, grade or "정보 없음")
            if is_pilot:
                reg_rules.append(_rule("R1", "2026 개인예산제 시범사업 대상 지역", "2026 시범지역"))
            if grade == "A_Excellent":
                reg_rules.append(_rule("R2", "장애인 편의시설 우수 등급", "인프라 우수(A)"))
            elif grade == "C_Moderate":
                reg_rules.append(_rule("R3", "이동 지원 우선 고려 필요", "인프라 보완(C)"))
            if onto.get("is_pilot_beneficiary_r8"):
                reg_rules.append(_rule("R8", "시범지역 거주 이용자 확인", "시범지역 대상자"))
            score = reg.get("composite_livability_index")
            reg_items = [
                {
                    "id": "시범여부",
                    "name": f"{reg['korean_name']} · {'2026 시범지역 해당' if is_pilot else '비시범지역 (모의계획 가능)'}",
                    "meta": f"지역 인프라 {grade_ko}" + (f" · 생활여건지수 {score}점" if score is not None else ""),
                    "tags": [r["label"] for r in reg_rules],
                },
                {
                    "id": "지역인프라",
                    "name": f"복지시설 {reg.get('total_welfare_facilities', 0):,}곳 · 무장애 관광지 {reg.get('barrier_free_tour_count', 0):,}곳",
                    "meta": f"장애인 화장실 {reg.get('disabled_toilet_count', 0):,}곳 · 장애인 주차장 {reg.get('disabled_parking_count', 0):,}곳",
                },
            ]
            query_extra["region"] = reg["korean_name"]
        steps.append({
            "id": "region",
            "title": "지역 정보 확인",
            "source_class": "이용자 조건",
            "predicate": "거주 지역 확인",
            "target_class": "지역 정보",
            "filter": f"{reg['korean_name']} (지역코드 {reg['sigungu_code']})" if reg else (ctx.get("region_text") or "지역 미입력"),
            "scanned": len(store.regions),
            "matched": 1 if reg else 0,
            "inferred_rules": reg_rules,
            "items": reg_items,
            "effect": "시범지역 여부와 지역 인프라 등급 확인 완료" if reg else "일치하는 지역 정보 없음",
        })

        clusters = reg_res.get("accessibility_poi_clusters") or []
        poi_summary = onto.get("poi_summary") or {}
        poi_items = [
            {
                "id": _POI_LABELS.get(str(c.get("place_type") or ""), "편의시설"),
                "name": str(c.get("korean_name") or _POI_LABELS.get(str(c.get("place_type") or ""), "편의시설"))[:80],
                "meta": _poi_meta(c),
            }
            for c in clusters[:5]
        ]
        steps.append({
            "id": "poi",
            "title": "주변 무장애 편의시설",
            "source_class": "지역 정보",
            "predicate": "주변 편의시설",
            "target_class": "무장애 편의시설",
            "filter": f"{reg['korean_name']} 연결 편의시설 현황" if reg else "지역 미매칭",
            "scanned": len(store.poi_clusters),
            "matched": len(clusters),
            "items": poi_items,
            "effect": (
                "편의시설 보완 필요 지역 → 이동 지원 활동 우선 추천"
                if onto.get("infra_gap_grade") == "C_Moderate"
                else f"지역 내 무장애 편의시설 {poi_summary.get('total_places', 0):,}곳 확인"
            ),
        })

        primary = normalize_disability_code(ctx.get("primary_disability") or "") if ctx.get("primary_disability") else ""
        secs = [normalize_disability_code(c) for c in (ctx.get("secondary_disabilities") or []) if c]
        codes = list(dict.fromkeys([c for c in [primary, *secs] if c]))
        if not codes and (onto.get("coverage_gap") or {}).get("found"):
            codes = [onto["coverage_gap"]["disability"]["disability_code"]]
        dis_objs = [store.disabilities[c] for c in codes if c in store.disabilities]
        gap_objs = onto.get("coverage_gap_disabilities") or [d for d in dis_objs if d.get("is_nhis_coverage_gap")]
        dis_rules = (
            [_rule("R7", "건강보험 보조기기 0건 · 타기관 지원 가능", "건보 사각지대", len(gap_objs))]
            if gap_objs else []
        )
        dis_items = [
            {
                "id": d["disability_code"],
                "name": f"{d['korean_name']}" + (" · 건강보험 지원 없음" if d.get("is_nhis_coverage_gap") else ""),
                "meta": (
                    f"건강보험 {d['nhis_device_count']}건 · 고용공단 {d['kead_device_count']}건 · "
                    f"복지부 교부 {d['mohw_grant_device_count']}건 · 복지서비스 {d['welfare_service_count']}건"
                ),
                "tags": ["건보 사각지대 → 타기관 안내"] if d.get("is_nhis_coverage_gap") else [_MAJOR_LABELS.get(d.get("major_category") or "", "장애유형")],
            }
            for d in dis_objs[:4]
        ]
        warn_codes = [w.get("code") for w in (output.get("warnings") or []) if isinstance(w, dict) and w.get("code")]
        steps.append({
            "id": "disability",
            "title": "장애유형별 지원 채널 진단",
            "source_class": "이용자 조건",
            "predicate": "장애유형 확인",
            "target_class": "장애유형",
            "filter": ", ".join(f"{d['korean_name']}({d['disability_code']})" for d in dis_objs) if dis_objs else "장애유형 미입력",
            "scanned": len(store.disabilities),
            "matched": len(dis_objs),
            "inferred_rules": dis_rules,
            "items": dis_items,
            "effect": (
                "건강보험 급여 사각지대 감지 → 고용공단·복지부 지원 우선 안내"
                if gap_objs
                else (f"확인 사항 {len(warn_codes)}건 반영" if warn_codes else "건강보험 포함 전 채널 보조기기·서비스 조회 가능")
            ),
        })

    elif node == "ontology_enricher":
        onto = output.get("ontology_context") or {}
        devs_res = onto.get("assistive_devices") or {}
        svcs_res = onto.get("welfare_services") or {}
        rules_res = onto.get("nhis_rules") or {}
        citations = output.get("policy_citations") or []

        dcode = str(devs_res.get("disability_code") or raw_details.get("disability_code") or "D00")
        dis_name = _dis_label(dcode, store)
        query_extra["disability"] = dis_name
        income_raw = str(devs_res.get("income_bracket") or ctx.get("income_bracket") or "general")
        is_low = income_raw.lower() in _LOW_INCOME_KEYS
        income_ko = _INCOME_LABELS.get(income_raw, income_raw)
        query_extra["income"] = income_ko
        keywords = ctx.get("keywords") or []
        rag_query = " ".join(["개인예산제", "보조기기", *keywords[:5]])
        query_extra["rag_query"] = rag_query

        top_devs = devs_res.get("top_devices") or []
        flags = devs_res.get("summary_flags") or {}
        dev_rules: list[dict[str, Any]] = []
        if flags.get("inspection_required_count_R4"):
            dev_rules.append(_rule("R4", "구입 후 전문의 확인(검수) 필요", "전문의 검수 필요", int(flags["inspection_required_count_R4"])))
        if flags.get("low_income_zero_copay_count_R5"):
            dev_rules.append(_rule("R5", "수급자·차상위 본인부담 0원", "저소득 0원 지원", int(flags["low_income_zero_copay_count_R5"])))
        if flags.get("high_cost_nhis_preapproval_count_R6"):
            dev_rules.append(_rule("R6", "100만원 이상 건보 기기 사전승인", "고가 사전승인", int(flags["high_cost_nhis_preapproval_count_R6"])))
        sub_counts = Counter(_SUBCLASS_LABELS.get(str(d.get("subclass") or ""), "기타") for d in top_devs if isinstance(d, dict))
        raw_sub = Counter(str(d.get("subclass") or "") for d in top_devs if isinstance(d, dict))
        dev_filter = f"{dis_name} 지원 가능 기기 · 소득: {income_ko}" + (" (지적·자폐 포함)" if dcode == "D99" else "")
        steps.append({
            "id": "device",
            "title": "맞춤 보조기기 탐색",
            "source_class": "장애유형",
            "predicate": "지원 가능 기기",
            "target_class": "맞춤 보조기기",
            "filter": dev_filter,
            "scanned": len(store.devices),
            "matched": int(devs_res.get("total_matched") or len(top_devs)),
            "returned": len(top_devs),
            "inferred_rules": dev_rules,
            "subclass_counts": {
                "nhis": raw_sub.get("NHISInsuredDevice", 0),
                "kead": raw_sub.get("KEADWorkDevice", 0),
                "mohw": raw_sub.get("MOHWGrantDevice", 0),
            },
            "facts": [{"label": k, "value": f"{v}건 추출"} for k, v in sub_counts.items()],
            "items": [_device_item(d, is_low, store) for d in top_devs[:5] if isinstance(d, dict)],
            "effect": f"맞는 기기 {int(devs_res.get('total_matched') or len(top_devs))}건 중 우선순위 상위 {len(top_devs)}건 선별",
        })

        top_svcs = svcs_res.get("top_services") or []
        svc_items = [
            {
                "id": _DOMAIN_LABELS.get(str(s.get("domain") or ""), "복지"),
                "name": str(s.get("korean_name") or "")[:90],
                "meta": str(s.get("ministry_or_org") or "관계기관")[:120],
                "tags": [_dis_label(str(c), store) for c in (s.get("disability_codes") or [])[:2]],
            }
            for s in top_svcs[:5] if isinstance(s, dict)
        ]
        steps.append({
            "id": "service",
            "title": "공적 복지서비스 연계 탐색",
            "source_class": "장애유형",
            "predicate": "연계 복지서비스",
            "target_class": "공적 복지서비스",
            "filter": f"{dis_name} 및 장애인 공통 대상 복지서비스",
            "scanned": len(store.services),
            "matched": int(svcs_res.get("total_matched") or len(top_svcs)),
            "returned": len(top_svcs),
            "items": svc_items,
            "effect": f"연계 가능한 공적서비스 {int(svcs_res.get('total_matched') or len(top_svcs))}건 중 상위 {len(top_svcs)}건 확보",
        })

        matched_rules = rules_res.get("rules") or []
        rule_items = [
            {
                "id": str(r.get("rule_id") or "").replace("NHIS_RULE_", "규칙 ") or "규칙",
                "name": str(r.get("korean_name") or "")[:90],
                "meta": "구입 후 전문의 검수확인서 제출 필요" if r.get("inspection_required") else "처방·승인 절차 확인 대상",
                "tags": ["전문의 검수 필요"] if r.get("inspection_required") else ["검수 불필요"],
            }
            for r in matched_rules[:5] if isinstance(r, dict)
        ]
        steps.append({
            "id": "rule",
            "title": "건강보험 지급·검수 규칙 확인",
            "source_class": "장애유형",
            "predicate": "적용 지급규칙",
            "target_class": "건보 지급규칙",
            "filter": f"{dis_name}에 적용되는 건보 지급규칙",
            "scanned": len(store.rules),
            "matched": int(rules_res.get("total_matched") or len(matched_rules)),
            "items": rule_items,
            "effect": (
                f"처방·승인·검수 절차 규칙 {len(matched_rules)}건 확인"
                if matched_rules else "해당 장애유형의 직접 건보 지급규칙 없음 (대체 지원 안내)"
            ),
        })

        steps.append({
            "id": "rag",
            "title": "관련 정책·지침 원문 검색",
            "source_class": "이용자 조건",
            "predicate": "관련 정책 검색",
            "target_class": "정책·지침 원문",
            "filter": f'검색어 "{rag_query}" · {dis_name}',
            "scanned": len(store.policy_chunks),
            "matched": len(citations),
            "items": [_rag_item(c, store) for c in citations[:5] if isinstance(c, dict)],
            "effect": f"공식 정책 문서 {len(citations)}건 추출 → 추천 후보 출처 연결",
        })

    elif node == "candidate_recommender":
        cands = [c for c in (output.get("candidates") or []) if isinstance(c, dict)]
        dev_cands = [c for c in cands if c.get("source_type") == "assistive_device"]
        svc_cands = [c for c in cands if c.get("source_type") == "welfare_service"]
        act_cands = [c for c in cands if c.get("source_type") == "activity"]
        grounded_items = []
        for c in [*dev_cands, *svc_cands][:5]:
            price = c.get("unit_price")
            price_txt = "본인부담 0원" if price == 0 else (_krw(price) if isinstance(price, int) else "비용 확인 필요")
            cit = c.get("policy_citation") if isinstance(c.get("policy_citation"), dict) else None
            linked = [f"출처: {cit['program_name'][:24]}"] if cit and cit.get("program_name") else []
            grounded_items.append({
                "id": "보조기기" if c.get("source_type") == "assistive_device" else "복지서비스",
                "name": str(c.get("title") or "")[:90],
                "meta": price_txt + (f" · {cit['chunk_id']}" if cit and cit.get("chunk_id") else ""),
                "tags": [str(b)[:32] for b in (c.get("ontology_badges") or [])[:3]],
                "linked": linked,
            })
        steps.append({
            "id": "grounding",
            "title": "온톨로지 항목 → 맞춤 후보 채택",
            "source_class": "보조기기 · 복지서비스",
            "predicate": "후보로 채택",
            "target_class": "추천 후보 목록",
            "filter": f"활동 {len(act_cands)}건 + 보조기기 {len(dev_cands)}건 + 복지서비스 {len(svc_cands)}건",
            "scanned": len(cands),
            "matched": len(dev_cands) + len(svc_cands),
            "items": grounded_items,
            "effect": "온톨로지에 실존하는 기기·서비스만 추려 추천 후보에 반영",
        })

    elif node == "candidate_policy_retriever":
        requested = raw_details.get("requested_candidate_ids") or []
        matched_map = raw_details.get("matched_policy_ids") or {}
        pool_by_id = ctx.get("pool_by_id") or {}
        items = []
        for cid in requested[:5]:
            info = pool_by_id.get(str(cid), {})
            chunk_id = matched_map.get(cid)
            if chunk_id:
                rag = _rag_item({"chunk_id": chunk_id}, store)
                items.append({
                    "id": rag["id"],
                    "name": f"{info.get('title') or cid} → {rag['name']}"[:110],
                    "meta": rag["meta"],
                    "tags": ["근거 연결 완료", chunk_id],
                })
            else:
                items.append({
                    "id": "미확인",
                    "name": str(info.get("title") or cid)[:90],
                    "meta": "정책 원문 1,628건 재검색 결과 직접 일치 문서 없음 → 이용 조건 확인 안내 표시",
                    "tags": ["기관 확인 필요"],
                })
        steps.append({
            "id": "rag",
            "title": "누락된 정책 근거 추가 검색",
            "source_class": "누락·근거 점검",
            "predicate": "출처 정밀 재검색",
            "target_class": "정책·지침 원문",
            "filter": f"근거가 비어 있던 후보 {len(requested)}건 대상 재검색",
            "scanned": len(store.policy_chunks),
            "matched": len(matched_map),
            "items": items,
            "effect": f"{len(requested)}건 중 {len(matched_map)}건의 정책 출처를 찾아 후보에 연결",
        })

    elif node == "policy_grounder":
        checklist = [c for c in (output.get("policy_checklist") or []) if isinstance(c, dict)]
        citations = [c for c in (output.get("policy_citations") or []) if isinstance(c, dict)]
        active_items = ctx.get("active_items") or []
        linked_devs = []
        linked_rule_ids: list[str] = []
        for it in active_items:
            cid = it.get("candidate_id") or ""
            if it.get("source_type") == "assistive_device" and cid.startswith("dev_"):
                dev = store.devices_by_id.get(cid.replace("dev_", "", 1))
                if dev:
                    linked_devs.append(dev)
                    for rid in dev.get("rule_ids") or []:
                        if rid in store.rules and rid not in linked_rule_ids:
                            linked_rule_ids.append(rid)

        rule_inferred: list[dict[str, Any]] = []
        checklist_ids = {str(c.get("rule_id") or "") for c in checklist}
        if "R1_R8" in checklist_ids:
            rule_inferred.append(_rule("R1", "시범지역 접수·상담 가능", "2026 시범지역"))
            rule_inferred.append(_rule("R8", "시범지역 이용자 확인", "시범지역 대상자"))
        if "R7" in checklist_ids:
            rule_inferred.append(_rule("R7", "건강보험 급여 사각지대 안내", "건보 사각지대"))
        if "R4" in checklist_ids:
            rule_inferred.append(_rule("R4", "구입 후 전문의 검수 필수", "전문의 검수 필요"))
        if "R5" in checklist_ids:
            rule_inferred.append(_rule("R5", "저소득 본인부담 0원 대상", "저소득 0원 지원"))
        if "R6" in checklist_ids:
            rule_inferred.append(_rule("R6", "100만원 이상 구입 전 승인 필요", "고가 사전승인"))

        via_device = bool(linked_rule_ids)
        steps.append({
            "id": "rule",
            "title": "최종 계획 필수 절차·규칙 확인",
            "source_class": "맞춤 보조기기" if via_device else "장애유형",
            "predicate": "기기별 필수규칙" if via_device else "적용 지급규칙",
            "target_class": "건보 지급규칙",
            "filter": (
                f"선택한 보조기기 {len(linked_devs)}건의 연결 규칙 확인"
                if via_device else "선택한 항목과 장애유형 기준 필수 확인 사항 정리"
            ),
            "scanned": len(store.rules),
            "matched": len(checklist),
            "inferred_rules": rule_inferred,
            "items": [
                {
                    "id": str(c.get("rule_id") or "확인").replace("NHIS_RULE_", "규칙 ")[:16],
                    "name": str(c.get("title") or "")[:95],
                    "meta": str(c.get("detail") or "").replace("\n", " ")[:130],
                }
                for c in checklist[:5]
            ],
            "effect": f"최종 계획서에 필수 확인 사항 {len(checklist)}건 첨부",
        })

        search_terms = ["개인예산제", "이용계획", *(it["title"] for it in active_items[:4])]
        query_extra["rag_query"] = " ".join(search_terms)
        steps.append({
            "id": "rag",
            "title": "최종 계획 정책 출처 확인",
            "source_class": "이용자 조건",
            "predicate": "관련 정책 검색",
            "target_class": "정책·지침 원문",
            "filter": f'검색어 "{query_extra["rag_query"][:80]}"',
            "scanned": len(store.policy_chunks),
            "matched": len(citations),
            "items": [_rag_item(c, store) for c in citations[:5]],
            "effect": f"최종 계획서 근거 출처 {len(citations)}건 확정",
        })

    elif node == "counselor_analyst":
        report = output.get("counselor_report") or {}
        vs = report.get("verified_sources") or {}
        reg_b = vs.get("region_basis")
        dis_b = vs.get("disability_basis") or []
        dev_rules = vs.get("device_rules") or []
        pol_docs = vs.get("policy_documents") or []
        if reg_b:
            steps.append({
                "id": "region",
                "title": "상담사용 지역 근거 정리",
                "source_class": "이용자 조건",
                "predicate": "거주 지역 확인",
                "target_class": "지역 정보",
                "filter": str(reg_b.get("region_name") or ""),
                "scanned": len(store.regions),
                "matched": 1,
                "items": [{
                    "id": "지역근거",
                    "name": f"{reg_b.get('region_name')} · {'2026 시범지역' if reg_b.get('is_pilot_2026') else '비시범지역'}",
                    "meta": f"인프라 {reg_b.get('infra_grade_label') or '정보 없음'} · 편의시설 묶음 {reg_b.get('poi_cluster_count', 0)}건",
                }],
                "effect": "상담 보고서의 지역 현황 근거 섹션 구성",
            })
        if dis_b:
            steps.append({
                "id": "disability",
                "title": "상담사용 장애유형 지원현황 정리",
                "source_class": "이용자 조건",
                "predicate": "장애유형 확인",
                "target_class": "장애유형",
                "filter": ", ".join(str(d.get("korean_name") or "") for d in dis_b),
                "scanned": len(store.disabilities),
                "matched": len(dis_b),
                "inferred_rules": (
                    [_rule("R7", "건강보험 급여 사각지대", "건보 사각지대")]
                    if any(d.get("is_nhis_coverage_gap") for d in dis_b) else []
                ),
                "items": [
                    {
                        "id": str(d.get("code") or ""),
                        "name": str(d.get("korean_name") or ""),
                        "meta": f"건강보험 {d.get('nhis_device_count', 0)} · 고용공단 {d.get('kead_device_count', 0)} · 복지부 {d.get('mohw_grant_device_count', 0)} · 서비스 {d.get('welfare_service_count', 0)}건",
                        "tags": ["건보 사각지대"] if d.get("is_nhis_coverage_gap") else [],
                    }
                    for d in dis_b[:4]
                ],
                "effect": "상담 보고서의 지원 채널 안내 근거 반영",
            })
        if dev_rules:
            steps.append({
                "id": "rule",
                "title": "상담사용 보조기기 규칙 정리",
                "source_class": "맞춤 보조기기",
                "predicate": "기기별 필수규칙",
                "target_class": "건보 지급규칙",
                "filter": f"선택 보조기기 {len(dev_rules)}건",
                "scanned": len(store.rules),
                "matched": len(dev_rules),
                "items": [
                    {
                        "id": f"기기 {i + 1}",
                        "name": str(d.get("device_name") or "")[:80],
                        "meta": f"{d.get('program_name') or ''} · {_krw(d.get('price_krw'))}"[:140],
                        "tags": [
                            *(["전문의 검수 필요"] if d.get("inspection_required") else []),
                            *(["저소득 0원 지원"] if d.get("low_income_zero_copay") else []),
                            *(["고가 사전승인"] if d.get("high_cost_preapproval") else []),
                        ],
                    }
                    for i, d in enumerate(dev_rules[:5])
                ],
                "effect": "기기별 본인부담·검수·사전승인 근거 정리",
            })
        if pol_docs:
            steps.append({
                "id": "rag",
                "title": "상담사용 정책 원문 출처 정리",
                "source_class": "이용자 조건",
                "predicate": "관련 정책 검색",
                "target_class": "정책·지침 원문",
                "filter": f"검증 정책 문서 {len(pol_docs)}건",
                "scanned": len(store.policy_chunks),
                "matched": len(pol_docs),
                "items": [_rag_item(doc, store) for doc in pol_docs[:5]],
                "effect": "상담 보고서 하단 공식 근거 출처 첨부",
            })

    if not steps:
        return None
    triggered_rules, active_layers = _collect_triggered(steps)
    return {
        "source_node": node,
        "query": _query_summary(ctx, store, query_extra),
        "steps": steps,
        "triggered_rules": triggered_rules,
        "active_layers": active_layers,
    }


def _evidence(node: str, output: Any, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(output, dict):
        return {}
    trace = next((t for t in reversed(output.get("agent_trace") or [])
                  if isinstance(t, dict) and t.get("agent") == node), {})
    raw_details = trace.get("details") or {}
    details = {k: _compact(v) for k, v in raw_details.items() if k in _DETAIL_KEYS}
    if node == "ontology_enricher":
        context = output.get("ontology_context") or {}
        for key, field in (("assistive_devices", "top_devices"), ("welfare_services", "top_services")):
            rows = (context.get(key) or {}).get(field) or []
            names = [str(row.get("korean_name") or row.get("device_name") or row.get("service_name") or row.get("name") or row.get("title") or "")[:120]
                     for row in rows[:5] if isinstance(row, dict)]
            if any(names):
                details[key] = [name for name in names if name]
        citations = output.get("policy_citations") or []
        details["policy_ids"] = [str(c.get("chunk_id"))[:80] for c in citations[:6]
                                 if isinstance(c, dict) and c.get("chunk_id")]
    if node in {"candidate_recommender", "recommendation_supervisor"}:
        details["candidate_titles"] = [str(c.get("title", ""))[:120] for c in (output.get("candidates") or [])[:9]
                                       if isinstance(c, dict) and c.get("title")]
    result: dict[str, Any] = {
        "decision": str(trace.get("decision") or "")[:360],
        "handoff_to": trace.get("handoff_to") if trace.get("handoff_to") in {*AGENT_ROLES, "END"} else None,
        "rules": _compact(trace.get("ontology_applied") or []),
        "details": details,
    }
    if onto_trace := _ontology_trace(node, ctx or {}, output, raw_details):
        result["ontology"] = onto_trace
    return result


class DemoTraceCallback(BaseCallbackHandler):
    """Observe the graph's actual root and named node lifecycle events."""

    run_inline = True

    def __init__(self, session: str, stage: str, root_id: UUID):
        self.session = session
        self.stage = stage
        self.root_id = root_id
        self.nodes: dict[UUID, tuple[str, float, dict[str, Any]]] = {}
        self.models: dict[UUID, str] = {}
        self.started = time.monotonic()

    def emit(self, kind: str, **fields: Any) -> None:
        _record(self.session, {"kind": kind, "stage": self.stage, "run_id": str(self.root_id), **fields})

    def on_chain_start(self, serialized: Any, inputs: Any, *, run_id: UUID,
                       metadata: dict[str, Any] | None = None, tags: list[str] | None = None, **kwargs: Any) -> None:
        if run_id == self.root_id:
            self.started = time.monotonic()
            self.emit("run_start")
            return
        node = (metadata or {}).get("langgraph_node")
        if node in AGENT_ROLES and kwargs.get("name") == node and any(t.startswith("graph:step:") for t in (tags or [])):
            self.nodes[run_id] = (node, time.monotonic(), _safe_node_context(node, inputs))
            self.emit("node_start", node=node, node_run_id=str(run_id))

    def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id == self.root_id:
            self.emit("run_end", duration_ms=round((time.monotonic() - self.started) * 1000))
        elif entry := self.nodes.pop(run_id, None):
            node, start, ctx = entry
            self.emit("node_end", node=node, node_run_id=str(run_id),
                      duration_ms=round((time.monotonic() - start) * 1000), **_evidence(node, outputs, ctx))

    def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id == self.root_id:
            self.emit("run_error", error=type(error).__name__)
        elif entry := self.nodes.pop(run_id, None):
            self.emit("node_error", node=entry[0], node_run_id=str(run_id), error=type(error).__name__)

    def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: UUID,
                            metadata: dict[str, Any] | None = None, **kwargs: Any) -> None:
        node = (metadata or {}).get("langgraph_node")
        if node in AGENT_ROLES:
            self.models[run_id] = node
            self.emit("model_start", node=node)

    def on_llm_end(self, response: Any, *, run_id: UUID, **kwargs: Any) -> None:
        if node := self.models.pop(run_id, None):
            self.emit("model_end", node=node)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        if node := self.models.pop(run_id, None):
            self.emit("model_error", node=node, error=type(error).__name__)
