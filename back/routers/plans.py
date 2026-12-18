"""Shared plan viewing & formatted text export endpoints (/api/v1/plans/*)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from agent.ontology_store import get_ontology_store
from agent.tools import get_target_budget
from back.database import get_db
from back.models.session import SharedPlan
from back.routers.sessions import get_session_or_404
from back.services.voucher_calc import KST

router = APIRouter(prefix="/api/v1/plans", tags=["plans"])
VOUCHER_LABELS = {
    "activity": "활동지원",
    "day": "주간활동",
    "after": "방과후활동",
    "rehab": "발달재활",
}


def _loads(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def _won(n: int) -> str:
    return f"{int(n):,}원"


def public_plan_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    # Reapply the allowlist on reads to cover snapshots stored before sharing was restricted.
    def pick(obj: dict[str, Any], *keys: str) -> dict[str, Any]:
        return {k: obj[k] for k in keys if k in obj}

    plan = snapshot.get("plan") or {}
    return {
        "profile": pick(snapshot.get("profile") or {}, "sido", "sigungu"),
        "budget": pick(snapshot.get("budget") or {}, "months", "target_budget", "total_limit"),
        "ontology_context": pick(snapshot.get("ontology_context") or {}, "is_pilot_2026_r1", "is_pilot_beneficiary_r8"),
        "plan": {
            **pick(plan, "name", "total_cost", "remaining_budget"),
            "items": [pick(item, "title", "count", "unit_label", "unit_price") for item in plan.get("items", [])],
        } if plan else None,
        "policy_citations": snapshot.get("policy_citations") or [],
    }


@router.get("/shared/{share_code}")
async def get_shared_plan(share_code: str, response: Response, db: AsyncSession = Depends(get_db)):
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
    response.headers["Cache-Control"] = "no-store"
    snapshot = _loads(shared.plan_snapshot_json, {})
    checklist = _loads(shared.policy_checklist_json, [])
    return {
        "share_code": shared.share_code,
        "created_at": shared.created_at.isoformat() if shared.created_at else None,
        "expires_at": shared.expires_at.isoformat() if shared.expires_at else None,
        "snapshot": public_plan_snapshot(snapshot),
        "policy_checklist": checklist,
    }


@router.get("/{session_id}/export-text")
async def export_plan_text(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    store = get_ontology_store()
    plans = _loads(sess.plans_json, [])
    if sess.status != "confirmed" or not plans:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_READY", "message": "내보낼 계획이 아직 확정되지 않았습니다."},
        )
    idx = min(sess.active_plan_index, len(plans) - 1)
    plan = plans[idx]
    budget = _loads(sess.budget_json, {})
    onto = _loads(sess.ontology_context_json, {})
    checklist = _loads(sess.policy_checklist_json, [])

    sec_codes = _loads(sess.secondary_disabilities_json, [])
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
        "플랜에이블 개인예산 모의 이용계획서",
        f"[{plan.get('name', '선택 조합')}] · 작성일 {today_txt}",
        "",
        f"이용자: {age_txt} · {sess.sido} {sess.sigungu}{pilot_txt}",
        f"복지관: {sess.welfare_center or '미등록'}",
        f"등록 장애: {dis_name} ({sess.severity})",
        f"바우처: {voucher_txt}",
        f"계획 기간: {budget.get('months', 6)}개월 (전환 비율 {budget.get('conversion_ratio', 20)}%)",
        "",
        "[이용 예정 항목]",
    ]
    for it in plan.get("items", []):
        cnt = int(it.get("count", 0))
        if cnt <= 0:
            continue
        sub = int(it.get("unit_price", 0)) * cnt
        badges = f" ({', '.join(it.get('ontology_badges') or [])})" if it.get("ontology_badges") else ""
        lines.append(f"- {it.get('title')} {cnt}{it.get('unit_label', '회')} : {_won(sub)}{badges}")

    target_budget = get_target_budget(budget)
    total_limit = int(budget.get("total_limit", target_budget))
    total_cost = int(plan.get("total_cost") or 0)
    lines.extend([
        "",
        f"총 사용 예정: {_won(total_cost)}",
        f"전환 한도: {_won(total_limit)} / 희망 예산: {_won(target_budget)}",
        f"남은 예산: {_won(target_budget - total_cost)}",
    ])

    if checklist:
        lines.append("")
        lines.append("[온톨로지 규정 체크리스트]")
        for item in checklist[:5]:
            lines.append(f"- {item.get('title')}: {item.get('detail')}")

    lines.extend(["", "※ 모의계획이며 실제 신청이 아닙니다."])
    text = "\n".join(lines)
    return {"session_id": sess.id, "share_code": sess.share_code, "text": text}
