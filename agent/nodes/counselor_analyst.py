"""Counselor Case-Brief Synthesis Agent: chat analysis, verified provenance, full user plan, and applicant intake."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.supervisor import make_trace
from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.plan_rules import item_price, plan_months
from agent.presentation import checklist_for_display, plain_badges, plain_text, policy_detail
from agent.prompts import COUNSELOR_ANALYST_SYSTEM_PROMPT
from agent.state import CounselorAnalysisOutput, PlanableAgentState
from agent.tools import get_target_budget, search_policy_chunks

logger = logging.getLogger(__name__)
_KST = timezone(timedelta(hours=9))

_INCOME_LABELS = {
    "basic_livelihood": "기초생활수급자",
    "near_poverty": "차상위계층",
    "general": "일반",
}
_INFRA_GRADE_LABELS = {
    "A_Excellent": "우수 (A등급)",
    "B_Good": "양호 (B등급)",
    "C_Moderate": "보완 필요 (C등급)",
}
_VOUCHER_LABELS = {
    "activity": "장애인 활동지원서비스",
    "day": "발달장애인 주간활동서비스",
    "after": "청소년 발달장애인 방과후활동",
    "rehab": "발달재활서비스",
}
_SOURCE_TYPE_LABELS = {
    "activity": "활동·교육",
    "assistive_device": "보조기기",
    "welfare_service": "공적 복지서비스",
}
_PROGRAM_LABELS = {
    "NHIS_Insured": "국민건강보험공단 장애인보조기기 급여",
    "KEAD_Work": "한국장애인고용공단 보조공학기기 지원",
    "MOHW_Grant": "보건복지부 장애인보조기기 교부사업",
}
_NEED_KEYWORDS = (
    ("교육·직업훈련", ("자격증", "시험", "바리스타", "취업", "면접", "일자리", "직장", "컴퓨터", "코딩", "수업", "실습")),
    ("보조기기 지원", ("보조기기", "휠체어", "점자", "보청기", "키보드", "기기")),
    ("이동·외출 지원", ("이동", "외출", "출근", "콜택시", "차량", "교통")),
    ("건강·운동 활동", ("운동", "건강", "배드민턴", "수영", "요가", "산책", "체력")),
    ("사회관계·모임", ("친구", "모임", "소모임", "관계", "소통", "동호회")),
    ("자립생활 지원", ("자립", "독립", "요리", "베이킹", "돈", "경제", "생활")),
    ("문화·여가 활동", ("문화", "영화", "공연", "여행", "사진", "전시", "미술", "음악", "나들이")),
)


def _clean_document_title(raw_name: str) -> str:
    """Turn a raw file identifier into a clean official document title for counselor provenance."""
    name = (raw_name or "").strip()
    name = re.sub(r"^\d+_", "", name)
    name = re.sub(r"\.(?:md|pdf|txt|jsonl)$", "", name, flags=re.IGNORECASE)
    return " ".join(name.split()) or "보건복지부·관계기관 사업안내"


def _clean_excerpt(text: str, limit: int = 240) -> str:
    cleaned = policy_detail(text)
    flat = " ".join(cleaned.splitlines())
    if len(flat) <= limit:
        return flat
    head = flat[: limit + 1].rsplit(" ", 1)
    return (head[0] if len(head) == 2 else flat[:limit]) + "…"


def _format_voucher_detail(v: Dict[str, Any]) -> str:
    opt = str(v.get("option") or "")
    if v.get("mode") == "manual" or opt == "manual":
        return "통지서 금액 직접 입력"
    if v.get("mode") == "unknown":
        return "금액 미확인"
    if v.get("id") == "activity" and opt.isascii() and opt.isdecimal():
        return f"{int(opt) + 1}구간"
    return opt or "월 66시간"


def _extract_chat_transcript(state: PlanableAgentState) -> List[Dict[str, str]]:
    raw_history = state.get("chat_history") or []
    if raw_history:
        return [
            {
                "step": str(m.get("step") or "vision"),
                "role": str(m.get("role") or "user"),
                "content": plain_text(m.get("content")) if m.get("role") == "assistant" else str(m.get("content") or "").strip(),
            }
            for m in raw_history
            if str(m.get("content") or "").strip()
        ]
    # Fallback to LangGraph messages when invoked standalone without DB history
    transcript: List[Dict[str, str]] = []
    for msg in state.get("messages") or []:
        if isinstance(msg, HumanMessage):
            content = str(msg.content or "").strip()
            if content:
                transcript.append({"step": "vision", "role": "user", "content": content})
        elif hasattr(msg, "content"):
            content = plain_text(msg.content)
            if content:
                transcript.append({"step": "vision", "role": "assistant", "content": content})
    return transcript


def _build_deterministic_analysis(
    transcript: List[Dict[str, str]],
    vision_summary: Dict[str, Any],
    active_items: List[Dict[str, Any]],
    region_basis: Dict[str, Any] | None,
    disability_basis: List[Dict[str, Any]],
    device_rules: List[Dict[str, Any]],
    warnings: List[Dict[str, Any]],
    budget_summary: Dict[str, Any],
) -> Dict[str, Any]:
    vision_user_msgs = [m["content"] for m in transcript if m["step"] == "vision" and m["role"] == "user"]
    sim_user_msgs = [m["content"] for m in transcript if m["step"] == "simulation" and m["role"] == "user"]
    combined_text = " ".join([*vision_user_msgs, *sim_user_msgs, *(it["title"] for it in active_items)])

    keywords = list(dict.fromkeys(
        str(k).strip() for k in (vision_summary.get("keywords") or []) if str(k).strip()
    ))
    goals = list(dict.fromkeys(
        str(g).strip() for g in (vision_summary.get("goals") or []) if str(g).strip()
    ))
    if not goals and vision_user_msgs:
        goals = [msg[:100] for msg in vision_user_msgs[:4]]

    identified_needs: List[str] = []
    for label, terms in _NEED_KEYWORDS:
        if any(t in combined_text for t in terms):
            identified_needs.append(label)
    if any(it["source_type"] == "assistive_device" for it in active_items) and "보조기기 지원" not in identified_needs:
        identified_needs.append("보조기기 지원")
    if any(it["source_type"] == "welfare_service" for it in active_items):
        identified_needs.append("공적 복지서비스 연계")
    for n in vision_summary.get("needs") or []:
        n_txt = str(n).strip()
        if n_txt and n_txt not in identified_needs:
            identified_needs.append(n_txt)

    counseling_points: List[str] = []
    if region_basis:
        if region_basis["is_pilot_2026"]:
            counseling_points.append(
                f"{region_basis['region_name']}은(는) 2026 장애인 개인예산제 시범지역으로, 행정복지센터·담당 복지관 접수 일정 및 이용계획 승인 절차를 안내할 수 있습니다."
            )
        else:
            counseling_points.append(
                f"{region_basis['region_name']}은(는) 2026 시범지역이 아니므로 기존 바우처 조정 및 지역 복지관 연계 대안을 중심으로 상담을 진행해야 합니다."
            )

    gap_names = [d["korean_name"] for d in disability_basis if d["is_nhis_coverage_gap"]]
    if gap_names:
        counseling_points.append(
            f"{', '.join(gap_names)} 유형은 건강보험 보조기기 급여 사각지대에 해당하므로 한국장애인고용공단 보조공학기기 및 보건복지부 교부사업 연계를 우선 확인해야 합니다."
        )

    unpriced = [it["title"] for it in active_items if it["unit_price"] is None]
    if unpriced:
        counseling_points.append(
            f"단가 미확인 항목({', '.join(unpriced)})은 실제 제공기관·회당 비용 및 개인예산 집행 가능 여부를 별도로 확인해야 합니다."
        )

    preapproval_devs = [d["device_name"] for d in device_rules if d["high_cost_preapproval"]]
    if preapproval_devs:
        counseling_points.append(
            f"고가 건강보험 보조기기({', '.join(preapproval_devs)})는 구입 전 건강보험공단 사전승인 절차가 필수입니다."
        )
    inspect_devs = [d["device_name"] for d in device_rules if d["inspection_required"]]
    if inspect_devs:
        counseling_points.append(
            f"전문의 검수 대상 기기({', '.join(inspect_devs)})는 지급 후 검수확인서 제출 일정을 안내해야 합니다."
        )

    for w in warnings:
        title = plain_text(w.get("title"))
        msg = plain_text(w.get("message"))
        if title and msg and not any(title in p for p in counseling_points):
            counseling_points.append(f"{title}: {msg}")

    if sim_user_msgs:
        counseling_points.append(
            f"시뮬레이션 단계에서 이용자가 직접 요청한 조정 내역({len(sim_user_msgs)}건): " + " / ".join(sim_user_msgs[-3:])
        )

    # Concise factual counselor summary
    parts: List[str] = []
    if keywords:
        parts.append(f"이용자는 상담 전 대화에서 {', '.join(keywords[:5])} 분야에 주요 관심을 보였습니다.")
    elif vision_user_msgs:
        parts.append(f"이용자는 '{vision_user_msgs[0][:60]}' 등의 희망 활동을 직접 제시했습니다.")
    else:
        parts.append("이용자는 사전 대화 기록 없이 활동·지원 후보 선택을 중심으로 계획을 구성했습니다.")

    item_names = [it["title"] for it in active_items[:4]]
    if item_names:
        extra_cnt = len(active_items) - len(item_names)
        suffix = f" 외 {extra_cnt}건" if extra_cnt > 0 else ""
        parts.append(f"최종 모의계획에는 {', '.join(item_names)}{suffix}을(를) 포함했습니다.")

    parts.append(
        f"{budget_summary['months']}개월 희망 예산 {budget_summary['target_budget']:,}원 중 "
        f"{budget_summary['total_cost']:,}원({budget_summary['usage_pct']}%)을 배정했으며, "
        f"잔여 예산은 {budget_summary['remaining_budget']:,}원입니다."
    )

    return {
        "summary": " ".join(parts),
        "core_interests": keywords[:10],
        "desired_goals": goals[:5],
        "identified_needs": identified_needs[:8],
        "counseling_points": counseling_points[:8],
        "vision_turn_count": len(vision_user_msgs),
        "simulation_request_count": len(sim_user_msgs),
        "transcript": transcript,
    }


def _refine_analysis_with_llm(
    analysis: Dict[str, Any],
    applicant: Dict[str, Any],
    active_items: List[Dict[str, Any]],
) -> tuple[Dict[str, Any], str]:
    """Optionally enrich counselor summary with OpenRouter while strictly preserving factual grounding."""
    if not has_valid_openrouter_key() or not analysis["transcript"]:
        return analysis, "local_rules"
    try:
        payload = {
            "applicant": {
                "age": applicant["age"],
                "region": applicant["region_name"],
                "is_pilot_2026": applicant["is_pilot_2026"],
                "disability": applicant["primary_disability"],
                "income": applicant["income_bracket_label"],
            },
            "user_messages": [m for m in analysis["transcript"] if m["role"] == "user"][-12:],
            "selected_items": [{"title": it["title"], "count": it["count"], "unit_price": it["unit_price"]} for it in active_items],
            "baseline_points": analysis["counseling_points"],
        }
        llm = get_openrouter_llm(temperature=0.1, streaming=False, reasoning=True, max_output_tokens=768)
        out = llm.with_structured_output(CounselorAnalysisOutput).invoke([
            SystemMessage(content=COUNSELOR_ANALYST_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ])
        if out and out.summary:
            refined = dict(analysis)
            clean_sum = " ".join(plain_text(out.summary).split())
            if 15 <= len(clean_sum) <= 450:
                refined["summary"] = clean_sum
            if out.desired_goals:
                goals = [" ".join(plain_text(g).split()) for g in out.desired_goals if plain_text(g)]
                if goals:
                    refined["desired_goals"] = list(dict.fromkeys(goals))[:5]
            if out.counseling_points:
                extra_pts = [" ".join(plain_text(p).split()) for p in out.counseling_points if plain_text(p)]
                merged = list(dict.fromkeys([*analysis["counseling_points"], *extra_pts]))
                refined["counseling_points"] = merged[:8]
            return refined, "openrouter"
    except Exception as exc:
        logger.warning("OpenRouter counselor analysis fallback (%s)", type(exc).__name__)
    return analysis, "local_rules"


def counselor_analyst_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Synthesize a counselor-grade case brief with chat analysis, full provenance, user plan, and profile."""
    store = get_ontology_store()
    profile = state.get("profile") or {}
    budget = state.get("budget") or {}
    onto_ctx = state.get("ontology_context") or {}
    plans = state.get("plans") or []
    idx = int(state.get("active_plan_index") or 0)
    active_plan = plans[idx] if plans and 0 <= idx < len(plans) else {"name": "선택 조합", "items": []}
    warnings = [
        {"level": str(w.get("level") or "info"), "title": plain_text(w.get("title")), "message": plain_text(w.get("message"))}
        for w in (state.get("warnings") or [])
    ]

    # 1. Verified Region & Disability Ontology Basis
    sigungu_code = str(profile.get("sigungu_code") or "")
    reg = store.regions.get(sigungu_code)
    region_basis: Dict[str, Any] | None = None
    if reg:
        region_basis = {
            "region_name": reg["korean_name"],
            "is_pilot_2026": bool(reg["is_personal_budget_pilot_2026"]),
            "infra_grade_label": _INFRA_GRADE_LABELS.get(reg["infra_gap_grade"], reg["infra_gap_grade"] or "정보 없음"),
            "livability_index": reg["composite_livability_index"],
            "welfare_facilities": reg["total_welfare_facilities"],
            "barrier_free_tour_count": reg["barrier_free_tour_count"],
            "disabled_toilet_count": reg["disabled_toilet_count"],
            "disabled_parking_count": reg["disabled_parking_count"],
            "poi_cluster_count": len(reg.get("poi_cluster_ids") or []),
        }

    primary_code = normalize_disability_code(str(profile.get("primary_disability") or ""))
    secondary_codes = [
        normalize_disability_code(str(c)) for c in (profile.get("secondary_disabilities") or []) if c
    ]
    all_dis_codes = list(dict.fromkeys([c for c in [primary_code, *secondary_codes] if c and c != "D00"]))

    disability_basis: List[Dict[str, Any]] = []
    for code in all_dis_codes:
        d = store.disabilities.get(code)
        if d:
            disability_basis.append({
                "code": d["disability_code"],
                "korean_name": d["korean_name"],
                "is_nhis_coverage_gap": bool(d["is_nhis_coverage_gap"]),
                "nhis_device_count": d["nhis_device_count"],
                "kead_device_count": d["kead_device_count"],
                "mohw_grant_device_count": d["mohw_grant_device_count"],
                "welfare_service_count": d["welfare_service_count"],
            })

    # 2. Applicant Intake Section (Requirement 4)
    primary_obj = store.disabilities.get(primary_code)
    primary_label = f"{primary_obj['korean_name']} ({primary_code})" if primary_obj else (primary_code or "미입력")
    secondary_labels = [
        f"{store.disabilities[c]['korean_name']} ({c})" if c in store.disabilities else c
        for c in secondary_codes if c and c != primary_code
    ]
    voucher_rows = [
        {
            "name": _VOUCHER_LABELS.get(str(v.get("id") or ""), str(v.get("id") or "")),
            "detail": _format_voucher_detail(v),
            "monthly_krw": v.get("resolved_monthly_krw"),
        }
        for v in (budget.get("vouchers") or [])
        if v.get("selected", True)
    ]

    applicant = {
        "writer_role": str(profile.get("writer_role") or "본인"),
        "birth_date": str(profile.get("birth_date") or "미입력"),
        "age": profile.get("age"),
        "region_name": reg["korean_name"] if reg else f"{profile.get('sido', '')} {profile.get('sigungu', '')}".strip() or "미입력",
        "sigungu_code": sigungu_code,
        "is_pilot_2026": bool(reg["is_personal_budget_pilot_2026"]) if reg else bool(onto_ctx.get("is_pilot_2026_r1")),
        "infra_gap_grade": region_basis["infra_grade_label"] if region_basis else "정보 없음",
        "livability_index": region_basis["livability_index"] if region_basis else None,
        "welfare_center": str(profile.get("welfare_center") or "미등록"),
        "primary_disability": primary_label,
        "secondary_disabilities": secondary_labels,
        "severity": str(profile.get("severity") or "미입력"),
        "income_bracket_label": _INCOME_LABELS.get(str(profile.get("income_bracket") or "general"), "일반"),
        "vouchers": voucher_rows,
        "warnings": warnings,
    }

    # 3. Complete User Plan & Device Provenance (Requirement 3 + part of Requirement 2)
    months = plan_months(budget)
    target_budget = get_target_budget(budget)
    total_limit = int(budget.get("total_limit") or target_budget)
    monthly_voucher_total = int(budget.get("monthly_voucher_total") or 0)
    monthly_limit = int(budget.get("monthly_limit") or 0)

    active_items: List[Dict[str, Any]] = []
    device_rules: List[Dict[str, Any]] = []
    search_terms: List[str] = ["개인예산제", "이용계획"]

    for raw_it in active_plan.get("items") or []:
        cnt = int(raw_it.get("count") or 0)
        if cnt <= 0:
            continue
        price = item_price(raw_it)
        title = plain_text(raw_it.get("title"))
        src_type = str(raw_it.get("source_type") or "activity")
        search_terms.append(title)
        active_items.append({
            "title": title,
            "source_type": src_type,
            "source_type_label": _SOURCE_TYPE_LABELS.get(src_type, src_type),
            "count": cnt,
            "unit_label": plain_text(raw_it.get("unit_label")) or "회",
            "unit_price": price,
            "subtotal": None if price is None else price * cnt,
            "badges": plain_badges(raw_it.get("ontology_badges") or []),
        })

        cand_id = str(raw_it.get("candidate_id") or "")
        if src_type == "assistive_device" and cand_id.startswith("dev_"):
            dev = store.devices_by_id.get(cand_id.replace("dev_", "", 1))
            if dev:
                device_rules.append({
                    "device_name": dev["korean_name"],
                    "program_name": _PROGRAM_LABELS.get(dev.get("source_program", ""), dev.get("source_program") or "보조기기 지원"),
                    "price_krw": dev.get("price_krw"),
                    "copay_general_krw": dev.get("estimated_copay_general_krw"),
                    "copay_low_income_krw": dev.get("estimated_copay_low_income_krw"),
                    "inspection_required": bool(dev.get("inferred_inspection_required")),
                    "high_cost_preapproval": bool(dev.get("inferred_high_cost_preapproval")),
                    "low_income_zero_copay": bool(dev.get("inferred_low_income_zero_copay")),
                    "rule_names": [
                        store.rules[rid]["korean_name"]
                        for rid in (dev.get("rule_ids") or [])
                        if rid in store.rules
                    ],
                })

    total_cost = sum(it["subtotal"] or 0 for it in active_items)
    remaining_budget = target_budget - total_cost
    usage_pct = round(total_cost / target_budget * 100, 1) if target_budget else 0.0
    checklist = checklist_for_display(state.get("policy_checklist") or [])

    user_plan = {
        "name": plain_text(active_plan.get("name")) or "선택 조합",
        "strategy": str(active_plan.get("strategy") or "balanced"),
        "description": plain_text(active_plan.get("description")),
        "months": months,
        "monthly_voucher_total": monthly_voucher_total,
        "monthly_limit": monthly_limit,
        "total_limit": total_limit,
        "target_budget": target_budget,
        "total_cost": total_cost,
        "remaining_budget": remaining_budget,
        "usage_pct": usage_pct,
        "has_pending_cost": any(it["unit_price"] is None for it in active_items),
        "items": active_items,
        "expected_changes": [plain_text(c) for c in (active_plan.get("expected_changes") or []) if plain_text(c)],
        "policy_checklist": checklist,
    }

    # 4. Verified Policy Document Provenance (Requirement 2)
    policy_docs: List[Dict[str, Any]] = []
    seen_chunks = set()

    def _add_chunk(chunk: Dict[str, Any]) -> None:
        cid = str(chunk.get("chunk_id") or "")
        if not cid or cid in seen_chunks:
            return
        seen_chunks.add(cid)
        page = str(chunk.get("page_num") or "").strip()
        policy_docs.append({
            "chunk_id": cid,
            "program_name": plain_text(chunk.get("program_name")) or "사업 안내",
            "rule_category": plain_text(chunk.get("rule_category")) or "일반 안내",
            "document_title": _clean_document_title(str(chunk.get("source_file") or "")),
            "section_title": plain_text(chunk.get("section_title")) or "관련 조항",
            "page_num": page if re.fullmatch(r"\d+(?:\s*[-–~]\s*\d+)?", page) else None,
            "excerpt": _clean_excerpt(str(chunk.get("content") or ""), limit=260),
        })

    for citation in state.get("policy_citations") or []:
        cid = citation.get("chunk_id")
        if cid and cid in store.policy_chunks_by_id:
            _add_chunk(store.policy_chunks_by_id[cid])

    if len(policy_docs) < 5:
        rag = search_policy_chunks(query=" ".join(search_terms[:6]), disability_query=primary_code, top_k=6)
        for ch in rag.get("chunks", []):
            _add_chunk(ch)
            if len(policy_docs) >= 6:
                break

    # 5. User Chat Analysis (Requirement 1)
    transcript = _extract_chat_transcript(state)
    baseline_analysis = _build_deterministic_analysis(
        transcript=transcript,
        vision_summary=state.get("vision_summary") or {},
        active_items=active_items,
        region_basis=region_basis,
        disability_basis=disability_basis,
        device_rules=device_rules,
        warnings=warnings,
        budget_summary=user_plan,
    )
    chat_analysis, source = _refine_analysis_with_llm(baseline_analysis, applicant, active_items)

    ontology_tags = list(onto_ctx.get("inferred_rules") or [])
    if device_rules:
        ontology_tags.append(f"DeviceRules({len(device_rules)})")
    if policy_docs:
        ontology_tags.append(f"PolicyChunks({len(policy_docs)})")

    report = {
        "session_id": str(state.get("session_id") or ""),
        "generated_at": datetime.now(_KST).strftime("%Y.%m.%d %H:%M"),
        "applicant": applicant,
        "chat_analysis": chat_analysis,
        "user_plan": user_plan,
        "verified_sources": {
            "region_basis": region_basis,
            "disability_basis": disability_basis,
            "device_rules": device_rules,
            "policy_documents": policy_docs,
        },
        "response_source": source,
    }

    return {
        "active_agent": "counselor_analyst",
        "next_agent": "END",
        "counselor_report": report,
        "response_source": source,
        "assistant_reply": "상담사용 분석 보고서를 정리했어요.",
        "agent_trace": [
            make_trace(
                agent="counselor_analyst",
                decision=(
                    f"채팅 {len(transcript)}건 분석 및 정책 근거 {len(policy_docs)}건, "
                    f"기기 규칙 {len(device_rules)}건을 통합해 상담사용 보고서 생성"
                ),
                handoff_to="END",
                ontology_applied=ontology_tags,
                details={
                    "chat_turns": len(transcript),
                    "policy_documents": len(policy_docs),
                    "device_rules": len(device_rules),
                    "response_source": source,
                },
            )
        ],
    }
