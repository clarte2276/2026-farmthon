"""Shared plan viewing & formatted text export endpoints (/api/v1/plans/*)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from agent.ontology_store import get_ontology_store
from back.database import get_db
from back.models.session import SharedPlan
from back.routers.sessions import get_session_or_404

router = APIRouter(prefix="/api/v1/plans", tags=["plans"])


def _loads(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def _won(n: int) -> str:
    return f"{int(n):,}원"


@router.get("/shared/{share_code}")
async def get_shared_plan(share_code: str, db: AsyncSession = Depends(get_db)):
    shared = await db.get(SharedPlan, share_code.upper())
    if not shared:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "SHARE_NOT_FOUND", "message": "공유된 이용계획서를 찾지 못했습니다."},
        )
    snapshot = _loads(shared.plan_snapshot_json, {})
    checklist = _loads(shared.policy_checklist_json, [])
    return {
        "share_code": shared.share_code,
        "created_at": shared.created_at.isoformat() if shared.created_at else None,
        "expires_at": shared.expires_at.isoformat() if shared.expires_at else None,
        "snapshot": snapshot,
        "policy_checklist": checklist,
    }


@router.get("/{session_id}/export-text")
async def export_plan_text(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    store = get_ontology_store()
    plans = _loads(sess.plans_json, [])
    if not plans:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_READY", "message": "내보낼 계획이 아직 생성되지 않았습니다."},
        )
    idx = min(sess.active_plan_index, len(plans) - 1)
    plan = plans[idx]
    budget = _loads(sess.budget_json, {})
    onto = _loads(sess.ontology_context_json, {})
    checklist = _loads(sess.policy_checklist_json, [])

    dis_name = store.disabilities.get(sess.primary_disability, {}).get("korean_name", sess.primary_disability or "미입력")
    age_txt = f"만 {sess.age}세" if sess.age is not None else "나이 미입력"
    pilot_txt = " (2026 개인예산제 시범지역)" if onto.get("is_pilot_2026_r1") else ""
    today_txt = datetime.now(timezone.utc).strftime("%Y.%m.%d")

    lines = [
        "플랜에이블 개인예산 모의 이용계획서",
        f"[{plan.get('name', '선택 조합')}] · 작성일 {today_txt}",
        "",
        f"이용자: {age_txt} · {sess.sido} {sess.sigungu}{pilot_txt}",
        f"복지관: {sess.welfare_center or '미등록'}",
        f"등록 장애: {dis_name} ({sess.severity})",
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

    target_budget = int(budget.get("target_budget") or budget.get("total_limit") or 0)
    total_cost = int(plan.get("total_cost") or 0)
    lines.extend([
        "",
        f"총 사용 예정: {_won(total_cost)}",
        f"희망 예산: {_won(target_budget)}",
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
