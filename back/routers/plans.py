"""Shared plan viewing & formatted text export endpoints (/api/v1/plans/*)."""

from __future__ import annotations

import base64
import json
import secrets
from datetime import datetime, timezone
from typing import Annotated, Any, List

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from agent.ontology_store import get_ontology_store
from agent.presentation import checklist_for_display, citation_for_display, plain_text
from agent.tools import get_target_budget
from back.database import get_db
from back.models.session import PlanSession, SharedPlan, loads_json
from back.routers.sessions import get_session_or_404
from back.services.agent_runner import run_agent_stage
from back.services.local_programs import match_local_programs
from back.services.plan_view import plan_view
from back.services.voucher_calc import KST
from back.session_access import require_session_access, require_session_write_access, session_expires_at

router = APIRouter(prefix="/api/v1/plans", tags=["plans"])
VOUCHER_LABELS = {
    "activity": "활동지원",
    "day": "주간활동",
    "after": "방과후활동",
    "rehab": "발달재활",
}


def _won(n: int) -> str:
    return f"{int(n):,}원"


def _clean_programs(programs: Any) -> list[dict[str, str]]:
    if not isinstance(programs, list):
        return []
    keys = ("title", "org", "place", "schedule", "fee", "status", "apply_url")
    return [
        {k: str(p[k]) for k in keys if k in p}
        for p in programs
        if isinstance(p, dict) and p.get("title") and p.get("apply_url")
    ]


def public_plan_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    # Reapply the allowlist on reads to cover snapshots stored before sharing was restricted.
    def pick(obj: dict[str, Any], *keys: str) -> dict[str, Any]:
        return {k: obj[k] for k in keys if k in obj}

    plan = snapshot.get("plan") or {}
    return {
        "budget": pick(snapshot.get("budget") or {}, "months", "target_budget", "total_limit"),
        "plan": {
            **pick(plan, "total_cost", "remaining_budget"),
            "name": plain_text(plan.get("name")) or "선택 조합",
            "items": [
                {
                    **pick(item, "count", "unit_price"),
                    "title": plain_text(item.get("title")),
                    "unit_label": plain_text(item.get("unit_label")) or "회",
                    **(
                        {"local_programs": _clean_programs(item.get("local_programs"))}
                        if _clean_programs(item.get("local_programs"))
                        else {}
                    ),
                }
                for item in plan.get("items", [])
            ],
        } if plan else None,
    }


@router.get("/shared/{share_code}")
async def get_shared_plan(
    share_code: Annotated[str, Path(pattern=r"^(?:[A-Za-z0-9]{8}|[A-Za-z2-7]{16})$")],
    db: AsyncSession = Depends(get_db),
):
    shared = await db.get(SharedPlan, share_code.upper())
    if not shared:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "SHARE_NOT_FOUND", "message": "공유된 이용계획서를 찾지 못했습니다."},
        )
    if shared.expires_at is not None:
        exp = shared.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=410,
                detail={"error_code": "SHARE_EXPIRED", "message": "공유 기간이 만료된 이용계획서입니다."},
            )
    snapshot = loads_json(shared.plan_snapshot_json, {})
    if snapshot.get("report_type") == "counselor" and isinstance(snapshot.get("counselor_report"), dict):
        counselor_report = dict(snapshot["counselor_report"])
        counselor_report.pop("session_id", None)
        counselor_report["share_code"] = shared.share_code
        payload: dict[str, Any] = {
            "share_code": shared.share_code,
            "report_type": "counselor",
            "created_at": shared.created_at.isoformat() if shared.created_at else None,
            "expires_at": shared.expires_at.isoformat() if shared.expires_at else None,
            "counselor_report": counselor_report,
        }
        if isinstance(snapshot.get("user_snapshot"), dict):
            payload["snapshot"] = public_plan_snapshot(snapshot["user_snapshot"])
        return payload
    return {
        "share_code": shared.share_code,
        "report_type": "user",
        "created_at": shared.created_at.isoformat() if shared.created_at else None,
        "expires_at": shared.expires_at.isoformat() if shared.expires_at else None,
        "snapshot": public_plan_snapshot(snapshot),
    }


@router.get("/{session_id}/export-text", dependencies=[Depends(require_session_access)])
async def export_plan_text(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    store = get_ontology_store()
    plans = loads_json(sess.plans_json, [])
    if sess.status != "confirmed" or not plans:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_READY", "message": "내보낼 계획이 아직 확정되지 않았습니다."},
        )
    idx = min(sess.active_plan_index, len(plans) - 1)
    budget = loads_json(sess.budget_json, {})
    plan = plan_view(plans[idx], budget, sido=sess.sido, sigungu=sess.sigungu, age=sess.age)
    onto = loads_json(sess.ontology_context_json, {})
    checklist = checklist_for_display(loads_json(sess.policy_checklist_json, []))
    citations = [citation_for_display(c) for c in loads_json(sess.policy_citations_json, [])]

    sec_codes = loads_json(sess.secondary_disabilities_json, [])
    dis_names: List[str] = []
    for code in [sess.primary_disability, *sec_codes]:
        if code:
            dis_names.append(store.disabilities.get(code, {}).get("korean_name", code))
    dis_name = ", ".join(dis_names) if dis_names else "미입력"

    voucher_parts: List[str] = []
    for v in budget.get("vouchers") or []:
        if not v.get("selected", True):
            continue
        vname = VOUCHER_LABELS.get(v.get("id", ""), v.get("id", ""))
        opt = str(v.get("option") or "")
        if v.get("mode") == "manual" or opt == "manual":
            detail = "직접 입력"
        elif v.get("mode") == "unknown":
            detail = "금액 미확인"
        elif v.get("id") == "activity" and opt.isascii() and opt.isdecimal():
            detail = f"{int(opt) + 1}구간"
        else:
            detail = opt or "월 66시간"
        voucher_parts.append(f"{vname} {detail}".strip())
    voucher_txt = ", ".join(voucher_parts) if voucher_parts else "미선택"

    age_txt = f"만 {sess.age}세" if sess.age is not None else "나이 미입력"
    pilot_txt = " (2026 개인예산제 시범지역)" if onto.get("is_pilot_2026_r1") else ""
    today_txt = datetime.now(KST).strftime("%Y.%m.%d")

    lines = [
        "온토리 개인예산 모의 이용계획서",
        f"[{plan.get('name', '선택 조합')}] · 작성일 {today_txt}",
        "",
        f"이용자: {age_txt} · {sess.sido} {sess.sigungu}{pilot_txt}",
        f"복지관: {sess.welfare_center or '미등록'}",
        f"등록 장애: {dis_name} ({sess.severity})",
        f"바우처: {voucher_txt}",
        f"계획 기간: {budget.get('months', 6)}개월",
        "",
        "[이용 예정 항목]",
    ]
    pending_cost = False
    for it in plan.get("items", []):
        cnt = int(it.get("count", 0))
        if cnt <= 0:
            continue
        price = it.get("unit_price")
        pending_cost |= price is None
        label = "비용 확인 필요" if price is None else _won(price * cnt)
        badges = f" ({', '.join(it.get('ontology_badges') or [])})" if it.get("ontology_badges") else ""
        lines.append(f"- {it.get('title')} {cnt}{it.get('unit_label', '회')}: {label}{badges}")
        for prog in it.get("local_programs") or []:
            lines.append(f"  · 신청 가능 프로그램: {prog['title']} ({prog['org']}, {prog['fee']}, {prog['status']}) {prog['apply_url']}")

    target_budget = get_target_budget(budget)
    total_limit = int(budget.get("total_limit", target_budget))
    total_cost = int(plan.get("total_cost") or 0)
    lines.extend([
        "",
        f"총 사용 예정: {_won(total_cost)}",
        f"총 한도: {_won(total_limit)} / 희망 예산: {_won(target_budget)}",
        f"남은 예산: {_won(target_budget - total_cost)}",
    ])

    if pending_cost:
        lines.append("비용을 확인하지 못한 항목은 총 사용 예정 금액과 남은 예산 계산에 넣지 않았어요.")
    if checklist:
        lines.extend(["", "[지원받기 전에 확인할 일]"])
        for item in checklist:
            lines.append(f"- {item['title']}")
            lines.extend(f"  • {note}" for note in item["detail"].splitlines())
    if citations:
        lines.extend(["", "[참고 정책·지침 원문 출처]"])
        for citation in citations:
            page = f" · {citation['page_num']}쪽" if citation["page_num"] else ""
            lines.append(f"- {citation['program_name']}{page}: {citation['summary']}")

    lines.extend(["", "※ 모의계획이며 실제 신청이 아닙니다."])
    text = "\n".join(lines)
    return {"session_id": sess.id, "share_code": sess.share_code, "text": text}


def _attach_programs_to_report(report: dict[str, Any], sess: PlanSession, active_plan: dict[str, Any]) -> None:
    by_title = {
        plain_text(it.get("title")): it
        for it in (active_plan.get("items") or [])
    }
    for it in (report.get("user_plan") or {}).get("items") or []:
        raw_it = by_title.get(it.get("title"), it)
        it["local_programs"] = match_local_programs(sess.sido, sess.sigungu, raw_it, age=sess.age)


@router.get("/{session_id}/counselor-report", dependencies=[Depends(require_session_access)])
async def get_counselor_report(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    plans = loads_json(sess.plans_json, [])
    if sess.status != "confirmed" or not plans:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_READY", "message": "상담사용 보고서를 생성할 확정 계획이 없습니다."},
        )
    out = await run_agent_stage(sess, stage="counselor_report", chat_history=list(sess.messages))
    report = dict(out.get("counselor_report") or {})
    idx = min(sess.active_plan_index, len(plans) - 1)
    _attach_programs_to_report(report, sess, plans[idx])
    report["share_code"] = sess.share_code
    return report


@router.post("/{session_id}/counselor-share", dependencies=[Depends(require_session_write_access)])
async def create_counselor_share(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    plans = loads_json(sess.plans_json, [])
    if sess.status != "confirmed" or not plans:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_READY", "message": "상담사용 보고서를 생성할 확정 계획이 없습니다."},
        )
    out = await run_agent_stage(sess, stage="counselor_report", chat_history=list(sess.messages))
    report = dict(out.get("counselor_report") or {})
    idx = min(sess.active_plan_index, len(plans) - 1)
    budget = loads_json(sess.budget_json, {})
    active_view = plan_view(plans[idx], budget, sido=sess.sido, sigungu=sess.sigungu, age=sess.age)
    _attach_programs_to_report(report, sess, plans[idx])
    share_code = base64.b32encode(secrets.token_bytes(10)).decode("ascii")
    while await db.get(SharedPlan, share_code) is not None:
        share_code = base64.b32encode(secrets.token_bytes(10)).decode("ascii")
    stored_report = {k: v for k, v in report.items() if k != "session_id"}
    stored_report["share_code"] = share_code
    user_snapshot = public_plan_snapshot({"budget": budget, "plan": active_view})
    db.add(
        SharedPlan(
            share_code=share_code,
            session_id=sess.id,
            plan_snapshot_json=json.dumps(
                {
                    "report_type": "counselor",
                    "counselor_report": stored_report,
                    "user_snapshot": user_snapshot,
                },
                ensure_ascii=False,
            ),
            expires_at=session_expires_at(sess.created_at),
        )
    )
    await db.commit()
    report["share_code"] = share_code
    return {"share_code": share_code, "report": report}
