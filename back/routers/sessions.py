"""Session lifecycle & Step 01 Profile/Budget endpoints (/api/v1/sessions/*)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.presentation import checklist_for_display, citation_for_display, plain_text
from back.database import get_db
from back.models.session import ChatMessage, PlanSession
from back.schemas.profile import BudgetUpdateRequest, ProfileUpdateRequest, SessionStateResponse
from back.services.agent_runner import run_agent_stage, session_to_profile_dict
from back.services.plan_view import item_view, plan_view, usable_candidates
from back.services.voucher_calc import calculate_budget_from_request, compute_age, get_eligible_vouchers
from back.session_access import (
    get_cookie_session_id,
    require_session_access,
    require_session_write_access,
    session_expires_at,
    session_not_found,
    set_session_cookie,
)

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])

INITIAL_VISION_GREETING = (
    "안녕하세요! 앞으로 어떤 일을 해 보고 싶으세요? 마음속에 그리는 모습이 있다면 편하게 들려주세요."
)


def _loads(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def serialize_session(sess: PlanSession) -> SessionStateResponse:
    profile = session_to_profile_dict(sess)
    all_codes = [c for c in [sess.primary_disability, *_loads(sess.secondary_disabilities_json, [])] if c]
    budget = _loads(sess.budget_json, {})
    if "eligibility" not in budget:
        budget["eligibility"] = get_eligible_vouchers(sess.age, all_codes)

    msgs = [
        {
            "id": m.id,
            "step": m.step,
            "role": m.role,
            "content": plain_text(m.content) if m.role == "assistant" else m.content,
            "metadata": _loads(m.metadata_json, {}),
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in (sess.messages or [])
    ]
    return SessionStateResponse(
        session_id=sess.id,
        status=sess.status,
        current_step=sess.current_step,
        profile=profile,
        budget=budget,
        ontology_context=_loads(sess.ontology_context_json, {}),
        warnings=[{**w, "title": plain_text(w.get("title")), "message": plain_text(w.get("message"))}
                  for w in _loads(sess.warnings_json, [])],
        vision_summary=_loads(sess.vision_summary_json, {}),
        chat_messages=msgs,
        candidates=[item_view(c) for c in usable_candidates(_loads(sess.candidates_json, []))],
        selected_candidate_ids=_loads(sess.selected_candidate_ids_json, []),
        plans=[plan_view(p, budget) for p in _loads(sess.plans_json, [])],
        active_plan_index=sess.active_plan_index,
        policy_checklist=checklist_for_display(_loads(sess.policy_checklist_json, [])),
        policy_citations=[citation_for_display(c) for c in _loads(sess.policy_citations_json, [])],
        share_code=sess.share_code,
    )


def clear_confirmation(sess: PlanSession) -> None:
    if sess.status == "confirmed":
        sess.policy_citations_json = "[]"
    sess.status = "draft"
    sess.share_code = None
    sess.policy_checklist_json = "[]"


def clear_plans(sess: PlanSession, step: int) -> None:
    clear_confirmation(sess)
    sess.plans_json = "[]"
    sess.selected_candidate_ids_json = "[]"
    sess.active_plan_index = 0
    sess.current_step = step


async def _refresh_profile_context(sess: PlanSession, budget_warnings: list[dict[str, str]]) -> None:
    agent_out = await run_agent_stage(sess, stage="validate_profile")
    warnings = {w["code"]: w for w in [*(agent_out.get("warnings") or []), *budget_warnings]}
    sess.ontology_context_json = json.dumps(agent_out.get("ontology_context") or {}, ensure_ascii=False)
    sess.warnings_json = json.dumps(list(warnings.values()), ensure_ascii=False)


async def get_session_or_404(db: AsyncSession, session_id: str) -> PlanSession:
    stmt = (
        select(PlanSession)
        .options(selectinload(PlanSession.messages))
        .where(PlanSession.id == session_id)
    )
    res = await db.execute(stmt)
    sess = res.scalar_one_or_none()
    if not sess or session_expires_at(sess.created_at) <= datetime.now(timezone.utc):
        raise session_not_found()
    return sess


@router.post("", response_model=SessionStateResponse, status_code=201)
async def create_session(response: Response, db: AsyncSession = Depends(get_db)):
    sess = PlanSession(current_step=1, status="draft")
    db.add(sess)
    await db.flush()
    # Seed initial Easy-Read vision greeting
    db.add(
        ChatMessage(
            session_id=sess.id,
            step="vision",
            role="assistant",
            content=INITIAL_VISION_GREETING,
        )
    )
    await db.commit()
    sess = await get_session_or_404(db, sess.id)
    set_session_cookie(response, sess.id, sess.created_at)
    return serialize_session(sess)


@router.get("/current", response_model=SessionStateResponse)
async def get_current_session(request: Request, db: AsyncSession = Depends(get_db)):
    return serialize_session(await get_session_or_404(db, get_cookie_session_id(request)))


@router.get("/{session_id}", response_model=SessionStateResponse, dependencies=[Depends(require_session_access)])
async def get_session(session_id: str, db: AsyncSession = Depends(get_db)):
    sess = await get_session_or_404(db, session_id)
    return serialize_session(sess)


@router.put("/{session_id}/profile", response_model=SessionStateResponse, dependencies=[Depends(require_session_write_access)])
async def update_profile(
    session_id: str,
    payload: ProfileUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    store = get_ontology_store()

    # Resolve sido/sigungu from sigungu_code if provided
    sido = payload.sido
    sigungu = payload.sigungu
    sigungu_code = payload.sigungu_code
    if sigungu_code and sigungu_code in store.regions:
        reg = store.regions[sigungu_code]
        sido = reg["sido"]
        sigungu = reg["sigungu"]
    elif sigungu:
        for r in store.regions.values():
            if r["sigungu"] == sigungu and (not sido or r["sido"] == sido):
                sigungu_code = r["sigungu_code"]
                sido = r["sido"]
                break

    primary_code = normalize_disability_code(payload.primary_disability)
    secondary_codes = list(dict.fromkeys(normalize_disability_code(d) for d in payload.secondary_disabilities if d))
    all_codes = [c for c in [primary_code, *secondary_codes] if c]
    age = compute_age(payload.birth_date)
    if payload.birth_date and age is None:
        raise HTTPException(422, detail={"error_code": "INVALID_BIRTH_DATE", "message": "생년월일을 확인해 주세요."})
    if any(c == "D00" or c not in store.disabilities for c in all_codes):
        raise HTTPException(422, detail={"error_code": "INVALID_DISABILITY", "message": "등록 장애유형을 확인해 주세요."})
    secondary_codes = [c for c in secondary_codes if c and c != primary_code]

    old_profile = session_to_profile_dict(sess)
    sess.writer_role = payload.writer_role
    sess.birth_date = payload.birth_date
    sess.age = age
    sess.sido = sido
    sess.sigungu = sigungu
    sess.sigungu_code = sigungu_code
    sess.welfare_center = payload.welfare_center
    sess.primary_disability = primary_code
    sess.secondary_disabilities_json = json.dumps(secondary_codes, ensure_ascii=False)
    sess.severity = payload.severity
    sess.income_bracket = payload.income_bracket
    if old_profile != session_to_profile_dict(sess):
        clear_plans(sess, 1)
        sess.candidates_json = "[]"
        sess.policy_citations_json = "[]"
        sess.ontology_context_json = "{}"

    budget = _loads(sess.budget_json, {})
    budget_warnings = []
    if "total_limit" in budget:
        recalc = calculate_budget_from_request(
            vouchers=budget.get("vouchers", []),
            months=budget.get("months", 6),
            target_budget=0 if budget.get("target_budget") == 0 else None,
            target_pct=budget.get("target_pct"),
            age=age,
            disability_codes=all_codes,
        )
        budget_warnings = recalc.pop("warnings")
        if recalc["total_limit"] == budget["total_limit"] and "target_budget" in budget:
            recalc["target_budget"] = min(budget["target_budget"], recalc["total_limit"])
        budget = recalc
    else:
        budget["eligibility"] = get_eligible_vouchers(age, all_codes)
    sess.budget_json = json.dumps(budget, ensure_ascii=False)
    await _refresh_profile_context(sess, budget_warnings)

    await db.commit()
    sess = await get_session_or_404(db, session_id)
    return serialize_session(sess)


@router.put("/{session_id}/budget", response_model=SessionStateResponse, dependencies=[Depends(require_session_write_access)])
async def update_budget(
    session_id: str,
    payload: BudgetUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    all_codes = [c for c in [sess.primary_disability, *_loads(sess.secondary_disabilities_json, [])] if c]
    ids = [v.id for v in payload.vouchers]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, detail={"error_code": "DUPLICATE_VOUCHER", "message": "같은 바우처는 한 번만 선택해 주세요."})

    calc = calculate_budget_from_request(
        vouchers=[v.model_dump() for v in payload.vouchers],
        months=payload.months,
        target_budget=payload.target_budget,
        target_pct=payload.target_pct,
        age=sess.age,
        disability_codes=all_codes,
    )

    budget_warnings = calc.pop("warnings")
    if calc != _loads(sess.budget_json, {}):
        clear_plans(sess, 2)
    sess.budget_json = json.dumps(calc, ensure_ascii=False)
    sess.current_step = max(sess.current_step, 2)
    await _refresh_profile_context(sess, budget_warnings)

    await db.commit()
    sess = await get_session_or_404(db, session_id)
    return serialize_session(sess)
