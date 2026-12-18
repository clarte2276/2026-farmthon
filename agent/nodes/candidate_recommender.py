"""Step 03 Nodes: ontology_enricher -> candidate_recommender."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.candidate_review import DEVICE_TERMS, find_candidate_citation, user_vision_messages
from agent.nodes.supervisor import make_trace
from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.presentation import INSPECTION, PREAPPROVAL, ZERO_COPAY, citation_for_display, plain_text
from agent.prompts import CANDIDATE_RECOMMENDER_SYSTEM_PROMPT
from agent.state import CandidateSelectionOutput, PlanableAgentState
from agent.tools import (
    get_nhis_benefit_rules,
    search_assistive_devices,
    search_policy_chunks,
    search_welfare_services,
)

logger = logging.getLogger(__name__)

# Curated activity catalog grounded on docs/planable.html
ACTIVITY_CATALOG: List[Dict[str, Any]] = [
    {"id": "act_cert", "title": "자격증 준비 수업", "category": "교육", "unit_price": 33500, "unit_label": "수업", "kw": ["바리스타", "자격증", "시험", "공부"], "schedule": "주 1회부터", "gain": "관심 있는 자격증 시험에 필요한 실습을 해 봐요."},
    {"id": "act_coffee", "title": "커피 소모임", "category": "모임", "unit_price": 33500, "unit_label": "모임", "kw": ["커피", "카페", "바리스타"], "schedule": "격주 일요일 15:00~17:00", "gain": "커피를 좋아하는 사람들과 정기적으로 만나 소통해요."},
    {"id": "act_practice", "title": "카페·현장 직무 실습", "category": "취업", "unit_price": 75000, "unit_label": "실습", "kw": ["카페", "취업", "직장", "일자리", "바리스타", "실습"], "schedule": "주 2회 오전 10:00~12:00", "gain": "현장 실습으로 일에 대한 자신감을 키워요."},
    {"id": "act_interview", "title": "면접·취업 준비 연습", "category": "취업", "unit_price": 58000, "unit_label": "연습", "kw": ["취업", "면접", "일자리", "직장"], "schedule": "주 1회 오후", "gain": "면접을 미리 연습해 긴장을 줄일 수 있어요."},
    {"id": "act_pc", "title": "컴퓨터·디지털 활용 교육", "category": "교육", "unit_price": 30000, "unit_label": "수업", "kw": ["컴퓨터", "코딩", "인터넷", "영상", "스마트폰", "키보드"], "schedule": "주 1회 오후", "gain": "컴퓨터와 스마트폰을 편하게 다루는 법을 익혀요."},
    {"id": "act_sport", "title": "맞춤 운동·건강 교실", "category": "건강", "unit_price": 30000, "unit_label": "수업", "kw": ["운동", "건강", "수영", "요가", "체력", "산책", "배드민턴"], "schedule": "주 2회 이내", "gain": "안전하게 몸을 움직이며 체력을 길러요."},
    {"id": "act_badminton", "title": "배드민턴 첫 체험", "category": "건강", "unit_price": 10000, "unit_label": "체험", "kw": ["배드민턴"], "schedule": "처음 한두 번 체험", "gain": "라켓을 잡아 보고 나에게 맞는 운동인지 알아봐요."},
    {"id": "act_cook", "title": "자립 요리·베이킹 수업", "category": "생활", "unit_price": 35000, "unit_label": "수업", "kw": ["요리", "음식", "베이킹", "빵", "자립"], "schedule": "격주 토요일 오전", "gain": "혼자서도 간단한 요리를 만들 수 있어요."},
    {"id": "act_art", "title": "미술·음악 창작 활동", "category": "문화", "unit_price": 28000, "unit_label": "수업", "kw": ["그림", "미술", "공예", "음악", "악기", "사진"], "schedule": "주 1회 오후", "gain": "좋아하는 것을 자유롭게 표현하는 시간을 가져요."},
    {"id": "act_friend", "title": "지역 친구·동호회 모임", "category": "관계", "unit_price": 20000, "unit_label": "모임", "kw": ["친구", "만나", "사람", "관계", "소통", "말하기"], "schedule": "주 1회 오후", "gain": "정기 모임으로 새로운 친구를 사귀어요."},
    {"id": "act_culture", "title": "무장애 문화·나들이 체험", "category": "문화", "unit_price": 25000, "unit_label": "체험", "kw": ["영화", "공연", "여행", "문화", "나들이", "외출"], "schedule": "계획 기간에 한두 번", "gain": "무장애 편의시설이 있는 곳을 편하게 다녀와요."},
    {"id": "act_move", "title": "외출·활동 이동 지원", "category": "이동", "unit_price": 13400, "unit_label": "외출", "kw": ["외출", "이동", "출근", "휠체어", "다니"], "schedule": "활동 일정에 맞춰 수시", "gain": "원하는 활동 장소까지 안전하고 편하게 오가요."},
    {"id": "act_live", "title": "자립 생활·돈 관리 연습", "category": "생활", "unit_price": 26000, "unit_label": "연습", "kw": ["자립", "독립", "돈", "경제", "생활"], "schedule": "주 1회 오후", "gain": "스스로 일정과 용돈을 관리하는 연습을 해요."},
]


def _device_display_name(dev: Dict[str, Any]) -> tuple[str, str]:
    """Return a user-friendly (title, category_label) without cryptic year suffixes."""
    raw_name = re.sub(r"\s*\([^)]*\d{4}[^)]*\)", "", dev.get("korean_name") or "").strip() or (dev.get("korean_name") or "보조기기")
    raw_cat = (dev.get("category_ko") or "").strip()
    cat_label = "보조기기"
    if raw_cat and raw_cat != "상용(신규)":
        # Extract concise parenthesized Korean name when category is long (e.g. "...(전동침대)" -> "전동침대")
        m_paren = re.search(r"\(([^()]{2,20})\)\s*$", raw_cat)
        cat_label = m_paren.group(1) if m_paren else raw_cat
    title = raw_name
    if cat_label != "보조기기" and cat_label not in raw_name and len(raw_name) <= 24:
        title = f"{raw_name} ({cat_label})"
    return title, cat_label


def _device_badges(dev: Dict[str, Any], is_low_income: bool) -> List[str]:
    badges: List[str] = []
    if is_low_income and dev.get("inferred_low_income_zero_copay"):
        badges.append(ZERO_COPAY)
    if dev.get("inferred_inspection_required"):
        badges.append(INSPECTION)
    if dev.get("inferred_high_cost_preapproval"):
        badges.append(PREAPPROVAL)
    if not badges:
        badges.append(plain_text(dev.get("source_program")) or "보조기기")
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

    devices_res = search_assistive_devices(dcode, income_bracket=income, limit=30)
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
            if d["device_id"] not in seen_dev_ids:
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

    citations = [citation_for_display(ch) for ch in policy_res.get("chunks", [])]

    return {
        "active_agent": "ontology_enricher",
        "next_agent": "candidate_recommender",
        "ontology_context": onto_ctx,
        "policy_citations": citations,
        "agent_trace": [
            make_trace(
                agent="ontology_enricher",
                decision=(
                    f"온톨로지 지식 조회 완료 (보조기기 {len(devices_res.get('top_devices', []))}건, "
                    f"복지서비스 {len(services_res.get('top_services', []))}건, 정책 근거 {len(citations)}건)"
                ),
                handoff_to="candidate_recommender",
                ontology_applied=list(onto_ctx.get("inferred_rules") or []),
                details={
                    "disability_code": dcode,
                    "devices_found": len(devices_res.get("top_devices", [])),
                    "services_found": len(services_res.get("top_services", [])),
                    "policy_chunks": len(citations),
                },
            )
        ],
    }


def _build_grounded_candidates(
    state: PlanableAgentState,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    profile = state.get("profile") or {}
    vision = state.get("vision_summary") or {}
    onto_ctx = state.get("ontology_context") or {}
    citations = state.get("policy_citations") or []

    keywords = list(vision.get("keywords") or [])
    msg_blob = " ".join(user_vision_messages(state))
    search_blob = " ".join(keywords) + " " + msg_blob

    income = profile.get("income_bracket") or "general"
    is_low_income = income in ("basic_livelihood", "near_poverty")
    is_grade_c = onto_ctx.get("infra_gap_grade") == "C_Moderate"
    is_r7_gap = bool(onto_ctx.get("coverage_gap_disabilities"))
    raw_by_id = get_ontology_store().policy_chunks_by_id
    raw_citations = [raw_by_id[c["chunk_id"]] for c in citations if c.get("chunk_id") in raw_by_id]
    retrieved = state.get("candidate_citations") or {}

    candidates: List[Dict[str, Any]] = []

    # Keep the full catalog available for the review while proposing four activities initially.
    scored_acts = []
    general = {"act_friend", "act_culture", "act_pc", "act_live"}
    for act in ACTIVITY_CATALOG:
        if act["unit_price"] <= 0:
            continue
        hits = sum(1 for k in act["kw"] if k in search_blob)
        if act["id"] == "act_badminton" and hits:
            hits += 1
        if is_grade_c and act["id"] == "act_move":
            hits += 2
        scored_acts.append((hits, act))
    scored_acts.sort(key=lambda x: x[0], reverse=True)

    reserve = []
    for hits, act in scored_acts:
        badges = []
        if hits > 0:
            badges.append("이야기와 관련")
        if is_grade_c and act["id"] == "act_move":
            badges.append("이동 도움을 먼저 살펴봐요")
        activity = {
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
            "policy_citation": None,
        }
        if len(candidates) < 4 and (hits or act["id"] in general):
            candidates.append(activity)
        else:
            reserve.append(activity)

    # 2. Grounded Assistive Devices from final_ontology.ttl (top 3, diverse titles & R4/R5/R6)
    top_devices = (onto_ctx.get("assistive_devices") or {}).get("top_devices") or []
    picked_devices: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()

    def _try_pick(dev: Dict[str, Any]) -> bool:
        title_key = _device_display_name(dev)[0]
        if dev in picked_devices or title_key in seen_titles:
            return False
        picked_devices.append(dev)
        seen_titles.add(title_key)
        return True

    # Give a named device type priority within the eligible ontology matches.
    device_terms = [term for term in DEVICE_TERMS if term in search_blob]
    for term in device_terms:
        for dev in top_devices:
            if len(picked_devices) >= 3:
                break
            if term in "".join(_device_display_name(dev)).replace(" ", "") and _try_pick(dev):
                break

    # Prefer diverse rules/programs while avoiding duplicate device names.
    for pred in (
        lambda d: d.get("inferred_high_cost_preapproval") or d.get("inferred_inspection_required"),
        lambda d: d.get("subclass") != "NHISInsuredDevice" and d.get("inferred_low_income_zero_copay"),
        lambda d: True,
    ):
        for dev in top_devices:
            if len(picked_devices) >= 3:
                break
            if pred(dev) and _try_pick(dev):
                break
    for dev in top_devices:
        if len(picked_devices) >= 3:
            break
        _try_pick(dev)

    for dev in picked_devices:
        display_title, cat_label = _device_display_name(dev)
        raw_price = dev.get("price_krw")
        if is_low_income and dev.get("inferred_low_income_zero_copay"):
            est_price = 0
            price_note = "본인부담 0원 지원 가능"
        else:
            copay = dev.get("estimated_copay_general_krw")
            est_price = copay if isinstance(copay, int) and copay >= 0 and not is_low_income else (
                raw_price if isinstance(raw_price, int) and raw_price > 0 else None
            )
            price_note = f"모의 금액 {est_price:,}원" if est_price is not None else "비용 확인 필요"

        badges = _device_badges(dev, is_low_income)
        if is_r7_gap and dev.get("source_program") in ("KEAD_Work", "MOHW_Grant"):
            badges.append("다른 기관의 지원을 받을 수 있는지 확인해요")

        candidate = {
            "id": f"dev_{dev['device_id']}",
            "title": display_title,
            "category": cat_label,
            "source_type": "assistive_device",
            "description": f"보조기기 · {plain_text(dev.get('source_program')) or '보조기기 안내'} · {price_note}",
            "unit_price": est_price,
            "unit_label": "대",
            "schedule_hint": "처방·승인 절차 후 지원",
            "expected_gain": f"{cat_label}로 일상과 활동의 불편을 줄일 수 있어요.",
            "related_to_vision": True,
            "ontology_badges": badges,
            "device_id": dev["device_id"],
            "service_id": None,
        }
        candidates.append({
            **candidate,
            "policy_citation": retrieved.get(candidate["id"]) or find_candidate_citation(candidate, raw_citations),
        })

    # 3. Grounded Welfare Services from final_ontology.ttl (top 2)
    top_services = (onto_ctx.get("welfare_services") or {}).get("top_services") or []
    for svc in top_services[:2]:
        candidate = {
            "id": f"svc_{svc['service_id']}",
            "title": svc["korean_name"],
            "category": "복지 지원",
            "source_type": "welfare_service",
            "description": plain_text(svc.get("summary") or "이용할 수 있는지 담당 기관에 확인해 보세요.")[:140],
            "unit_price": 0,
            "unit_label": "연계",
            "schedule_hint": svc.get("ministry_or_org") or "담당 기관 문의",
            "expected_gain": "기존 공적 복지서비스를 함께 연계해 개인예산 부담을 줄일 수 있어요.",
            "related_to_vision": True,
            "ontology_badges": ["공적서비스 연계"],
            "device_id": None,
            "service_id": svc["service_id"],
        }
        candidates.append({
            **candidate,
            "policy_citation": retrieved.get(candidate["id"]) or find_candidate_citation(candidate, raw_citations),
        })

    return candidates, [*candidates, *reserve]


def candidate_recommender_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Propose grounded candidates, then apply any explicit review feedback."""
    grounded, pool = _build_grounded_candidates(state)
    prior = [c["id"] for c in state.get("candidates") or []]
    source = "local_rules"
    chosen = grounded
    review = state.get("recommendation_review") or {}

    if state.get("recommendation_revisions"):
        by_id = {c["id"]: c for c in pool}
        required = review.get("required_ids", [])
        ids = dict.fromkeys([*prior[:1], *required, *prior, *(c["id"] for c in grounded)])
        limit = min(9, max(6, len(set([*prior, *required]))))
        chosen = [by_id[cid] for cid in ids if cid in by_id][:limit]
        if state.get("response_source") == "openrouter" or review.get("model_required_ids"):
            source = "openrouter"
    elif grounded and has_valid_openrouter_key():
        try:
            llm = get_openrouter_llm(temperature=0.2, streaming=False, max_output_tokens=768).with_structured_output(CandidateSelectionOutput)
            payload = {
                "vision_summary": state.get("vision_summary") or {},
                "candidates": [{k: c[k] for k in ("id", "title", "category", "description")} for c in grounded],
            }
            out = llm.invoke([
                SystemMessage(content=CANDIDATE_RECOMMENDER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ])
            by_id = {c["id"]: c for c in grounded}
            seen_ids = {cid: None for cid in (out.candidate_ids if out else []) if cid in by_id}
            verified = [by_id[cid] for cid in seen_ids]
            if verified:
                if len(verified) < 6:
                    verified.extend([c for c in grounded if c["id"] not in seen_ids][:6 - len(verified)])
                chosen = verified[:9]
                source = "openrouter"
        except Exception as exc:
            logger.warning("OpenRouter candidate_recommender fallback (%s)", type(exc).__name__)

    chosen_ids = [c["id"] for c in chosen]
    return {
        "active_agent": "candidate_recommender",
        "next_agent": "candidate_reviewer",
        "candidates": chosen,
        "candidate_pool": pool,
        "assistant_reply": f"함께 살펴볼 활동과 도움 {len(chosen)}가지를 정리했어요.",
        "response_source": source,
        "agent_trace": [
            make_trace(
                agent="candidate_recommender",
                decision=f"후보 {len(chosen)}건을 검토 요청",
                handoff_to="candidate_reviewer",
                details={
                    "candidate_ids": chosen_ids,
                    "added_ids": [cid for cid in chosen_ids if cid not in prior] if prior else [],
                    "response_source": source,
                    "revision": state.get("recommendation_revisions", 0),
                },
            )
        ],
    }
