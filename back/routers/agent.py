"""LangGraph Agent endpoints with SSE streaming (/api/v1/agent/*)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from agent.graph import get_graph_mermaid
from agent.plan_rules import apply_counts, limit_counts, plan_months, total_cost, update_totals
from agent.tools import get_target_budget
from back.config import settings
from back.database import AsyncSessionLocal, get_db
from back.models.session import ChatMessage, PlanSession, SharedPlan, loads_json
from back.routers.plans import public_plan_snapshot
from back.routers.sessions import clear_confirmation, clear_plans, get_session_or_404, serialize_session
from back.schemas.plan import ComposePlansRequest, FinalizePlanRequest, ModifyPlanRequest
from back.schemas.vision import VisionChatRequest
from back.services.agent_runner import check_rate_limit, run_agent_stage, sse_event, stream_recommendation
from back.services.plan_view import item_view, plan_view, usable_candidates
from back.session_access import require_session_write_access, session_expires_at

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])
logger = logging.getLogger(__name__)
WRITE_ACCESS = [Depends(require_session_write_access)]


def _wants_sse(request: Request, stream: bool | None) -> bool:
    if stream is not None:
        return stream
    accept = (request.headers.get("accept") or "").lower()
    return "text/event-stream" in accept


def _generate_share_code() -> str:
    return base64.b32encode(secrets.token_bytes(10)).decode("ascii")


def _retain_recent_chat(sess: PlanSession) -> None:
    # Preserve the initial greeting, then keep a rolling history instead of blocking new turns.
    excess = len(sess.messages) + 2 - 201
    if excess > 0:
        del sess.messages[1 : 1 + excess]


def _save_recommendation(sess: PlanSession, out: dict[str, Any]) -> None:
    clear_plans(sess, 3)
    sess.candidates_json = json.dumps(out.get("candidates") or [], ensure_ascii=False)
    sess.ontology_context_json = json.dumps(out.get("ontology_context") or {}, ensure_ascii=False)
    sess.policy_citations_json = json.dumps(out.get("policy_citations") or [], ensure_ascii=False)


def _recommendation_payload(sess: PlanSession, out: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": sess.id,
        "candidates": [item_view(c, sido=sess.sido, sigungu=sess.sigungu, age=sess.age) for c in out.get("candidates") or []],
        "policy_citations": out.get("policy_citations") or [],
        "assistant_reply": out.get("assistant_reply", ""),
        "response_source": out.get("response_source", "local_rules"),
    }


def _recommendation_progress(step: int, label: str, status: str) -> str:
    return sse_event("progress", {"step": step, "label": label, "status": status})


if not settings.production:
    @router.get("/graph-mermaid")
    async def graph_mermaid():
        return {"mermaid": get_graph_mermaid()}


@router.post("/{session_id}/vision/chat", dependencies=WRITE_ACCESS)
async def vision_chat(
    session_id: str,
    payload: VisionChatRequest,
    request: Request,
    stream: bool | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    check_rate_limit(session_id)

    out = await run_agent_stage(
        sess,
        stage="vision_chat",
        chat_history=list(sess.messages),
        extra={"user_message": payload.message},
    )
    reply = out.get("assistant_reply") or "이야기를 들려주셔서 고마워요!"
    source = out.get("response_source", "local_rules")
    summary = out.get("vision_summary") or {}
    turn_count = int(out.get("vision_turn_count") or summary.get("turn_count") or 1)
    ready = bool(summary.get("ready_for_candidates", turn_count >= 3))

    _retain_recent_chat(sess)
    db.add_all([
        ChatMessage(session_id=sess.id, step="vision", role="user", content=payload.message),
        ChatMessage(
            session_id=sess.id,
            step="vision",
            role="assistant",
            content=reply,
            metadata_json=json.dumps({"turn_count": turn_count, "response_source": source}, ensure_ascii=False),
        ),
    ])
    sess.vision_summary_json = json.dumps(summary, ensure_ascii=False)
    clear_plans(sess, 2)
    sess.candidates_json = "[]"
    sess.policy_citations_json = "[]"
    await db.commit()

    response_payload = {
        "session_id": sess.id,
        "reply": reply,
        "response_source": source,
        "turn_count": turn_count,
        "vision_summary": summary,
        "ready_for_candidates": ready,
    }

    if not _wants_sse(request, stream):
        return response_payload

    async def event_gen():
        # Stream reply smoothly in small chunks at a comfortable reading pace
        chunk_size = 3
        for i in range(0, len(reply), chunk_size):
            yield sse_event("token", {"token": reply[i : i + chunk_size]})
            await asyncio.sleep(0.032)
        yield sse_event("state", response_payload)
        yield sse_event("done", {"ok": True})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{session_id}/candidates/recommend", dependencies=WRITE_ACCESS)
async def recommend_candidates(
    session_id: str,
    request: Request,
    stream: bool | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    check_rate_limit(session_id)

    if not _wants_sse(request, stream):
        out = await run_agent_stage(sess, stage="recommend_candidates", chat_history=list(sess.messages))
        _save_recommendation(sess, out)
        await db.commit()
        return _recommendation_payload(sess, out)

    async def event_gen():
        try:
            inspect_label = "이야기 내용 살펴보기"
            search_label = "이야기에 맞는 활동과 지원 찾아보기"
            review_label = "빠진 활동이나 도움 확인하기"
            yield _recommendation_progress(1, inspect_label, "active")
            async with AsyncSessionLocal() as bg_db:
                bg_sess = await get_session_or_404(bg_db, session_id)
                out: dict[str, Any] = {}
                async for mode, data in stream_recommendation(bg_sess):
                    if mode == "values":
                        out = data
                    elif "supervisor" in data:
                        yield _recommendation_progress(1, inspect_label, "done")
                        yield _recommendation_progress(2, search_label, "active")
                    elif "candidate_recommender" in data:
                        yield _recommendation_progress(2, search_label, "done")
                        yield _recommendation_progress(3, review_label, "active")
                    elif update := data.get("recommendation_supervisor"):
                        target = update.get("next_agent")
                        if target == "candidate_policy_retriever":
                            yield _recommendation_progress(3, "지원 조건 근거 다시 찾아보기", "active")
                        elif target == "candidate_recommender":
                            yield _recommendation_progress(3, "빠진 활동과 도움 보완하기", "active")

                if out.get("active_agent") != "recommendation_supervisor" or out.get("next_agent") != "END":
                    raise RuntimeError("Recommendation ended before review completed.")
                _save_recommendation(bg_sess, out)
                await bg_db.commit()

                yield _recommendation_progress(3, review_label, "done")
                yield sse_event("result", _recommendation_payload(bg_sess, out))
                yield sse_event("done", {"ok": True})
        except Exception as exc:
            logger.warning("Candidate stream failed (%s)", type(exc).__name__)
            yield sse_event(
                "error",
                {
                    "error_code": "RECOMMEND_ERROR",
                    "message": "후보를 찾는 중 문제가 생겼어요. 다시 시도해 주세요.",
                },
            )

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{session_id}/plans/compose", dependencies=WRITE_ACCESS)
async def compose_plans(
    session_id: str,
    payload: ComposePlansRequest,
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    check_rate_limit(session_id)
    ids = payload.selected_candidate_ids
    available_ids = {c["id"] for c in usable_candidates(loads_json(sess.candidates_json, []))}
    if len(ids) != len(set(ids)) or not set(ids) <= available_ids:
        raise HTTPException(422, detail={"error_code": "INVALID_CANDIDATES", "message": "현재 후보에서 중복 없이 선택해 주세요."})

    clear_confirmation(sess)
    sess.selected_candidate_ids_json = json.dumps(ids, ensure_ascii=False)
    out = await run_agent_stage(sess, stage="compose_plans")
    plans = out.get("plans") or []
    sess.plans_json = json.dumps(plans, ensure_ascii=False)
    sess.active_plan_index = 0
    sess.warnings_json = json.dumps(out.get("warnings") or [], ensure_ascii=False)
    sess.current_step = 4
    await db.commit()

    views = [plan_view(p, loads_json(sess.budget_json, {}), sido=sess.sido, sigungu=sess.sigungu, age=sess.age) for p in plans]
    return {
        "session_id": sess.id,
        "plans": views,
        "active_plan_index": 0,
        "budget_valid": bool(out.get("budget_valid", True)),
        "budget_overflow_amount": int(out.get("budget_overflow_amount") or 0),
        "assistant_reply": out.get("assistant_reply", ""),
        "response_source": out.get("response_source", "local_rules"),
    }


@router.post("/{session_id}/plans/modify", dependencies=WRITE_ACCESS)
async def modify_plan(
    session_id: str,
    payload: ModifyPlanRequest,
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    check_rate_limit(session_id)

    plans = loads_json(sess.plans_json, [])
    if not plans or payload.active_plan_index >= len(plans):
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_FOUND", "message": "먼저 Step 04에서 계획 조합을 생성해 주세요."},
        )
    if payload.current_counts is not None and len(payload.current_counts) != len(plans[payload.active_plan_index]["items"]):
        raise HTTPException(400, detail={"error_code": "COUNT_MISMATCH", "message": "항목 횟수 개수가 일치하지 않습니다."})

    clear_confirmation(sess)
    out = await run_agent_stage(
        sess,
        stage="modify_plan",
        extra={
            "active_plan_index": payload.active_plan_index,
            "modification_request": payload.request,
            "current_counts": payload.current_counts,
        },
    )
    updated_plans = out.get("plans") or plans
    reply = out.get("assistant_reply", "요청을 반영해 횟수를 조정했어요.")

    _retain_recent_chat(sess)
    sess.messages.extend([
        ChatMessage(step="simulation", role="user", content=payload.request),
        ChatMessage(step="simulation", role="assistant", content=reply),
    ])
    sess.plans_json = json.dumps(updated_plans, ensure_ascii=False)
    sess.active_plan_index = payload.active_plan_index
    sess.warnings_json = json.dumps(out.get("warnings") or [], ensure_ascii=False)
    sess.current_step = 5
    await db.commit()

    views = [plan_view(p, loads_json(sess.budget_json, {}), sido=sess.sido, sigungu=sess.sigungu, age=sess.age) for p in updated_plans]
    active = views[payload.active_plan_index]
    return {
        "session_id": sess.id,
        "active_plan_index": payload.active_plan_index,
        "plan": active,
        "plans": views,
        "budget_valid": bool(out.get("budget_valid", True)),
        "budget_overflow_amount": int(out.get("budget_overflow_amount") or 0),
        "warnings": out.get("warnings") or [],
        "assistant_reply": reply,
        "response_source": out.get("response_source", "local_rules"),
        "session": serialize_session(sess).model_dump(),
    }


@router.post("/{session_id}/plans/finalize", dependencies=WRITE_ACCESS)
async def finalize_plan(
    session_id: str,
    payload: FinalizePlanRequest,
    db: AsyncSession = Depends(get_db),
):
    sess = await get_session_or_404(db, session_id)
    check_rate_limit(session_id)

    plans = loads_json(sess.plans_json, [])
    if not plans or payload.active_plan_index >= len(plans):
        raise HTTPException(
            status_code=400,
            detail={"error_code": "PLAN_NOT_FOUND", "message": "확정할 계획 조합을 찾지 못했습니다."},
        )

    active = plans[payload.active_plan_index]
    items = active.get("items") or []
    if payload.final_counts is not None and len(payload.final_counts) != len(items):
        raise HTTPException(
            status_code=400,
            detail={"error_code": "COUNT_MISMATCH", "message": "항목 횟수 개수가 일치하지 않습니다."},
        )

    budget = loads_json(sess.budget_json, {})
    months = plan_months(budget)
    target_budget = get_target_budget(budget)
    allowed = limit_counts(items, months, payload.final_counts)
    requested = payload.final_counts if payload.final_counts is not None else allowed
    requested_cost = total_cost([{**item, "count": count} for item, count in zip(items, requested)])
    remaining = target_budget - requested_cost

    if remaining < 0:
        overflow = abs(remaining)
        return JSONResponse(
            status_code=422,
            content={
                "error_code": "BUDGET_EXCEEDED",
                "message": f"예산을 {overflow:,}원 초과했습니다. 횟수를 줄인 뒤 다시 확정해 주세요.",
                "detail": {
                    "target_budget": target_budget,
                    "total_cost": requested_cost,
                    "overflow_amount": overflow,
                },
            },
        )

    if allowed != requested:
        raise HTTPException(422, detail={
            "error_code": "COUNT_LIMIT", "message": "활동별로 정해진 횟수나 이동 횟수를 넘었어요. 횟수를 줄여 주세요.",
        })
    apply_counts(items, months, allowed)
    update_totals(active, target_budget)
    plans[payload.active_plan_index] = active
    sess.plans_json = json.dumps(plans, ensure_ascii=False)
    sess.active_plan_index = payload.active_plan_index

    # Run LangGraph policy_grounder node
    out = await run_agent_stage(
        sess,
        stage="finalize_plan",
        extra={"active_plan_index": payload.active_plan_index},
    )
    checklist = out.get("policy_checklist") or []
    citations = out.get("policy_citations") or []

    share_code = _generate_share_code()
    while await db.get(SharedPlan, share_code) is not None:
        share_code = _generate_share_code()
    sess.share_code = share_code
    sess.policy_checklist_json = json.dumps(checklist, ensure_ascii=False)
    sess.policy_citations_json = json.dumps(citations, ensure_ascii=False)
    sess.current_step = 6
    sess.status = "confirmed"

    snapshot = public_plan_snapshot({
        "budget": budget,
        "plan": active,
    })
    db.add(SharedPlan(
        share_code=share_code,
        session_id=sess.id,
        plan_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
        expires_at=session_expires_at(sess.created_at),
    ))

    await db.commit()
    sess = await get_session_or_404(db, session_id)
    return {
        "session": serialize_session(sess).model_dump(),
        "share_code": share_code,
        "policy_checklist": checklist,
        "policy_citations": citations,
    }
