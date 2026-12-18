"""Step 03 Nodes: ontology_enricher -> candidate_recommender."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.prompts import CANDIDATE_RECOMMENDER_SYSTEM_PROMPT
from agent.state import CandidateListOutput, PlanableAgentState
from agent.tools import (
    get_nhis_benefit_rules,
    search_assistive_devices,
    search_policy_chunks,
    search_welfare_services,
)

logger = logging.getLogger(__name__)

# Curated activity catalog grounded on docs/planable.html
ACTIVITY_CATALOG: List[Dict[str, Any]] = [
    {"id": "act_cert", "title": "자격증 교육 (바리스타·직무)", "category": "교육", "unit_price": 33500, "unit_label": "수업", "kw": ["바리스타", "자격증", "시험", "공부", "배우"], "schedule": "매주 토요일 14:00~16:00", "gain": "자격증 시험에 필요한 실습을 차근차근 할 수 있어요."},
    {"id": "act_coffee", "title": "커피 소모임", "category": "모임", "unit_price": 33500, "unit_label": "모임", "kw": ["커피", "카페", "바리스타", "친구"], "schedule": "격주 일요일 15:00~17:00", "gain": "커피를 좋아하는 사람들과 정기적으로 만나 소통해요."},
    {"id": "act_practice", "title": "카페·현장 직무 실습", "category": "취업", "unit_price": 75000, "unit_label": "실습", "kw": ["카페", "취업", "직장", "일자리", "바리스타", "실습"], "schedule": "주 2회 오전 10:00~12:00", "gain": "현장 실습으로 일에 대한 자신감을 키워요."},
    {"id": "act_interview", "title": "면접·취업 준비 연습", "category": "취업", "unit_price": 58000, "unit_label": "연습", "kw": ["취업", "면접", "일자리", "직장"], "schedule": "주 1회 오후", "gain": "면접을 미리 연습해 긴장을 줄일 수 있어요."},
    {"id": "act_pc", "title": "컴퓨터·디지털 활용 교육", "category": "교육", "unit_price": 30000, "unit_label": "수업", "kw": ["컴퓨터", "코딩", "인터넷", "영상", "스마트폰", "키보드"], "schedule": "주 1회 오후", "gain": "컴퓨터와 스마트폰을 편하게 다루는 법을 익혀요."},
    {"id": "act_sport", "title": "맞춤 운동·건강 교실", "category": "건강", "unit_price": 30000, "unit_label": "수업", "kw": ["운동", "건강", "수영", "요가", "체력", "산책"], "schedule": "주 2회 오전", "gain": "안전하게 몸을 움직이며 체력을 길러요."},
    {"id": "act_cook", "title": "자립 요리·베이킹 수업", "category": "생활", "unit_price": 35000, "unit_label": "수업", "kw": ["요리", "음식", "베이킹", "빵", "자립"], "schedule": "격주 토요일 오전", "gain": "혼자서도 간단한 요리를 만들 수 있어요."},
    {"id": "act_art", "title": "미술·음악 창작 활동", "category": "문화", "unit_price": 28000, "unit_label": "수업", "kw": ["그림", "미술", "공예", "음악", "악기", "사진"], "schedule": "주 1회 오후", "gain": "좋아하는 것을 자유롭게 표현하는 시간을 가져요."},
    {"id": "act_friend", "title": "지역 친구·동호회 모임", "category": "관계", "unit_price": 20000, "unit_label": "모임", "kw": ["친구", "만나", "사람", "관계", "소통", "말하기"], "schedule": "주 1회 오후", "gain": "정기 모임으로 새로운 친구를 사귀어요."},
    {"id": "act_culture", "title": "무장애 문화·나들이 체험", "category": "문화", "unit_price": 25000, "unit_label": "체험", "kw": ["영화", "공연", "여행", "문화", "나들이", "외출"], "schedule": "월 2회 주말", "gain": "무장애 편의시설이 있는 곳을 편하게 다녀와요."},
    {"id": "act_move", "title": "외출·활동 이동 지원", "category": "이동", "unit_price": 13400, "unit_label": "외출", "kw": ["외출", "이동", "출근", "휠체어", "다니"], "schedule": "활동 일정에 맞춰 수시", "gain": "원하는 활동 장소까지 안전하고 편하게 오가요."},
    {"id": "act_live", "title": "자립 생활·돈 관리 연습", "category": "생활", "unit_price": 26000, "unit_label": "연습", "kw": ["자립", "독립", "돈", "경제", "생활"], "schedule": "주 1회 오후", "gain": "스스로 일정과 용돈을 관리하는 연습을 해요."},
]


def _device_badges(dev: Dict[str, Any], is_low_income: bool) -> List[str]:
    badges: List[str] = []
    if is_low_income and dev.get("inferred_low_income_zero_copay"):
        badges.append("R5 저소득 0원")
    if dev.get("inferred_inspection_required"):
        badges.append("R4 전문의 검수")
    if dev.get("inferred_high_cost_preapproval"):
        badges.append("R6 사전승인 필수")
    if not badges:
        badges.append(dev.get("source_program", "보조기기"))
    return badges


def ontology_enricher_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Query final_ontology.ttl + final_policy_chunks.jsonl for devices, services, rules, and RAG citations."""
    profile = state.get("profile") or {}
    vision = state.get("vision_summary") or {}
    keywords = vision.get("keywords") or []

    dcode = normalize_disability_code(profile.get("primary_disability") or "D00")
    secondary_codes = [
        normalize_disability_code(c) for c in (profile.get("secondary_disabilities") or []) if c
    ]
    income = profile.get("income_bracket") or "general"

    devices_res = search_assistive_devices(dcode, income_bracket=income, limit=8)
    services_res = search_welfare_services(dcode, limit=8)
    rules_res = get_nhis_benefit_rules(dcode)

    # Supplement with secondary disabilities if present (keeping primary matches first)
    seen_dev_ids = {d["device_id"] for d in devices_res.get("top_devices", [])}
    seen_svc_ids = {s["service_id"] for s in services_res.get("top_services", [])}
    for sec in secondary_codes:
        if sec == dcode:
            continue
        sec_devs = search_assistive_devices(sec, income_bracket=income, limit=4)
        for d in sec_devs.get("top_devices", []):
            if d["device_id"] not in seen_dev_ids and len(devices_res["top_devices"]) < 12:
                seen_dev_ids.add(d["device_id"])
                devices_res["top_devices"].append(d)
        sec_svcs = search_welfare_services(sec, limit=4)
        for s in sec_svcs.get("top_services", []):
            if s["service_id"] not in seen_svc_ids and len(services_res["top_services"]) < 12:
                seen_svc_ids.add(s["service_id"])
                services_res["top_services"].append(s)

    rag_query = " ".join(["개인예산제", "보조기기", *keywords[:5]])
    policy_res = search_policy_chunks(query=rag_query, disability_query=dcode, top_k=6)

    onto_ctx = dict(state.get("ontology_context") or {})
    onto_ctx.update({
        "assistive_devices": devices_res,
        "welfare_services": services_res,
        "nhis_rules": rules_res,
    })

    citations = [
        {
            "chunk_id": ch.get("chunk_id"),
            "program_name": ch.get("program_name"),
            "source_file": ch.get("source_file"),
            "page_num": ch.get("page_num"),
            "section_title": ch.get("section_title"),
            "excerpt": (ch.get("content") or "")[:240],
        }
        for ch in policy_res.get("chunks", [])
    ]

    return {
        "ontology_context": onto_ctx,
        "policy_citations": citations,
    }


def _build_grounded_candidates(state: PlanableAgentState) -> List[Dict[str, Any]]:
    profile = state.get("profile") or {}
    vision = state.get("vision_summary") or {}
    onto_ctx = state.get("ontology_context") or {}
    citations = state.get("policy_citations") or []

    keywords = list(vision.get("keywords") or [])
    # Also scan user messages in case keywords are sparse
    msg_blob = " ".join(
        getattr(m, "content", "") if hasattr(m, "content") else str(m.get("content", "") if isinstance(m, dict) else m)
        for m in (state.get("messages") or [])
    )
    search_blob = " ".join(keywords) + " " + msg_blob

    income = profile.get("income_bracket") or "general"
    is_low_income = income in ("basic_livelihood", "near_poverty")
    is_grade_c = onto_ctx.get("infra_gap_grade") == "C_Moderate"
    is_r7_gap = bool(onto_ctx.get("coverage_gap_disabilities"))
    default_citation = citations[0] if citations else None

    candidates: List[Dict[str, Any]] = []

    # 1. Rank activities by vision match (top 4)
    scored_acts = []
    for act in ACTIVITY_CATALOG:
        hits = sum(1 for k in act["kw"] if k in search_blob)
        if is_grade_c and act["id"] == "act_move":
            hits += 2
        scored_acts.append((hits, act))
    scored_acts.sort(key=lambda x: x[0], reverse=True)

    for hits, act in scored_acts[:4]:
        badges = []
        if hits > 0:
            badges.append("이야기와 관련")
        if is_grade_c and act["id"] == "act_move":
            badges.append("R3 이동우선")
        candidates.append({
            "id": act["id"],
            "title": act["title"],
            "category": act["category"],
            "source_type": "activity",
            "description": act["gain"],
            "unit_price": act["unit_price"],
            "unit_label": act["unit_label"],
            "schedule_hint": act["schedule"],
            "expected_gain": act["gain"],
            "related_to_vision": hits > 0,
            "ontology_badges": badges,
            "device_id": None,
            "service_id": None,
            "policy_citation": default_citation,
        })

    # 2. Grounded Assistive Devices from final_ontology.ttl (top 3, diverse R4/R5/R6)
    top_devices = (onto_ctx.get("assistive_devices") or {}).get("top_devices") or []
    picked_devices: List[Dict[str, Any]] = []
    # Try to include at least one R4/R6 device if present so user sees real ontology rules clearly
    for pred in (
        lambda d: d.get("inferred_high_cost_preapproval") or d.get("inferred_inspection_required"),
        lambda d: d.get("inferred_low_income_zero_copay"),
        lambda d: True,
    ):
        for dev in top_devices:
            if len(picked_devices) >= 3:
                break
            if dev not in picked_devices and pred(dev):
                picked_devices.append(dev)
                break
    for dev in top_devices:
        if len(picked_devices) >= 3:
            break
        if dev not in picked_devices:
            picked_devices.append(dev)

    for dev in picked_devices:
        raw_price = dev.get("price_krw") or 0
        if is_low_income and dev.get("inferred_low_income_zero_copay"):
            est_price = 0
            price_note = f"정가 {raw_price:,}원 · 저소득 본인부담 0원 지원 가능"
        else:
            copay = dev.get("estimated_copay_general_krw")
            est_price = copay if (copay is not None and copay >= 0) else min(raw_price, 200000)
            price_note = f"정가 {raw_price:,}원 · 예상 본인부담 {est_price:,}원"

        badges = _device_badges(dev, is_low_income)
        if is_r7_gap and dev.get("source_program") in ("KEAD_Work", "MOHW_Grant"):
            badges.append("R7 대체채널 추천")

        # Pick the most relevant policy chunk for this device's program/category
        dev_citation = default_citation
        program_kw = {
            "NHIS_Insured": "건강보험",
            "KEAD_Work": "고용공단",
            "MOHW_Grant": "교부",
        }.get(dev.get("source_program", ""), "보조기기")
        for c in citations:
            hay = f"{c.get('program_name', '')} {c.get('section_title', '')} {c.get('excerpt', '')}"
            if (dev.get("category_ko") and dev["category_ko"] in hay) or program_kw in hay:
                dev_citation = c
                break

        candidates.append({
            "id": f"dev_{dev['device_id']}",
            "title": dev["korean_name"],
            "category": dev.get("category_ko") or "보조기기",
            "source_type": "assistive_device",
            "description": f"[{dev.get('source_program')}] {price_note} ({dev.get('vendor_name') or '지정업체'})",
            "unit_price": int(est_price),
            "unit_label": "대",
            "schedule_hint": "처방·승인 절차 후 지원",
            "expected_gain": f"{dev.get('category_ko') or '보조기기'}로 일상과 활동의 불편을 크게 줄일 수 있어요.",
            "related_to_vision": True,
            "ontology_badges": badges,
            "device_id": dev["device_id"],
            "service_id": None,
            "policy_citation": dev_citation,
        })

    # 3. Grounded Welfare Services from final_ontology.ttl (top 2)
    top_services = (onto_ctx.get("welfare_services") or {}).get("top_services") or []
    for svc in top_services[:2]:
        candidates.append({
            "id": f"svc_{svc['service_id']}",
            "title": svc["korean_name"],
            "category": svc.get("domain") or "복지서비스",
            "source_type": "welfare_service",
            "description": (svc.get("summary") or "지자체·중앙부처 연계 장애인 복지서비스예요.")[:140],
            "unit_price": 0,
            "unit_label": "연계",
            "schedule_hint": svc.get("ministry_or_org") or "담당 기관 문의",
            "expected_gain": "기존 공적 복지서비스를 함께 연계해 개인예산 부담을 줄일 수 있어요.",
            "related_to_vision": True,
            "ontology_badges": ["공적서비스 연계"],
            "device_id": None,
            "service_id": svc["service_id"],
            "policy_citation": default_citation,
        })

    return candidates


def candidate_recommender_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Combine vision summary + ontology facts into 6~9 personalized candidate cards."""
    grounded = _build_grounded_candidates(state)

    if has_valid_openrouter_key() and grounded:
        try:
            store = get_ontology_store()
            llm = get_openrouter_llm(temperature=0.2, streaming=False).with_structured_output(CandidateListOutput)
            payload = {
                "ontology_schema": store.schema_summary(),
                "vision_summary": state.get("vision_summary") or {},
                "profile": {
                    "disability": (state.get("profile") or {}).get("primary_disability"),
                    "income_bracket": (state.get("profile") or {}).get("income_bracket"),
                    "sigungu": (state.get("profile") or {}).get("sigungu"),
                },
                "grounded_pool": grounded,
            }
            out: CandidateListOutput | None = llm.invoke([
                SystemMessage(content=CANDIDATE_RECOMMENDER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ])
            # Strictly re-anchor ontology items to grounded pool so devices/services have 0% hallucination
            by_id = {c["id"]: c for c in grounded}
            seen_ids = set()
            verified: List[Dict[str, Any]] = []
            for item in (out.candidates if out is not None else []):
                d = item.model_dump()
                if d["id"] in seen_ids:
                    continue
                if d["id"] in by_id:
                    verified.append(by_id[d["id"]])
                elif d["source_type"] == "activity" and not d["id"].startswith(("dev_", "svc_")):
                    d.update(device_id=None, service_id=None, policy_citation=None, ontology_badges=[])
                    verified.append(d)
                else:
                    continue
                seen_ids.add(d["id"])
            if verified:
                if len(verified) < 6:
                    verified.extend([c for c in grounded if c["id"] not in seen_ids][:6 - len(verified)])
                return {
                    "candidates": verified[:9],
                    "assistant_reply": f"이야기와 온톨로지 근거를 바탕으로 맞춤 후보 {len(verified[:9])}개를 정리했어요.",
                }
        except Exception as exc:
            logger.warning("OpenRouter candidate_recommender fallback (%s)", type(exc).__name__)

    return {
        "candidates": grounded,
        "assistant_reply": f"이야기와 온톨로지·정책 근거를 바탕으로 맞춤 후보 {len(grounded)}개를 정리했어요.",
    }
