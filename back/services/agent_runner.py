"""LangGraph invocation wrapper with LangSmith metadata, DB hydration, rate limiting, and SSE helpers."""

from __future__ import annotations

import json
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from typing import Any, Deque, Dict, List
from uuid import uuid4

from fastapi import HTTPException, status
from langchain_core.messages import AIMessage, HumanMessage

from agent.config import build_runnable_config
from agent.graph import get_planable_graph
from back.config import settings
from back.models.session import ChatMessage, PlanSession, loads_json
from back.services.demo_trace import DemoTraceCallback

# Optional, bounded single-worker limiter. A value of zero disables it.
_RATE_BUCKETS: OrderedDict[str, Deque[float]] = OrderedDict()
_MAX_BUCKETS = 4096


def check_rate_limit(session_id: str) -> None:
    limit = settings.agent_rate_limit_per_min
    if not limit:
        return
    now = time.monotonic()
    bucket = _RATE_BUCKETS.setdefault(session_id, deque())
    _RATE_BUCKETS.move_to_end(session_id)
    if len(_RATE_BUCKETS) > _MAX_BUCKETS:
        _RATE_BUCKETS.popitem(last=False)
    while bucket and (now - bucket[0]) >= 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error_code": "RATE_LIMITED",
                "message": "잠시 요청이 너무 많아요. 1분 뒤에 다시 시도해 주세요.",
            },
            headers={"Retry-After": "60"},
        )
    bucket.append(now)


def session_to_profile_dict(sess: PlanSession) -> Dict[str, Any]:
    return {
        "writer_role": sess.writer_role,
        "birth_date": sess.birth_date,
        "age": sess.age,
        "sido": sess.sido,
        "sigungu": sess.sigungu,
        "sigungu_code": sess.sigungu_code,
        "welfare_center": sess.welfare_center,
        "primary_disability": sess.primary_disability,
        "secondary_disabilities": loads_json(sess.secondary_disabilities_json, []),
        "severity": sess.severity,
        "income_bracket": sess.income_bracket,
    }


def hydrate_agent_state(
    sess: PlanSession,
    stage: str,
    chat_history: List[ChatMessage] | None = None,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Build complete LangGraph input state from DB snapshot so sessions survive server restarts."""
    profile = session_to_profile_dict(sess)
    budget = loads_json(sess.budget_json, {})
    vision_summary = loads_json(sess.vision_summary_json, {})
    ontology_context = loads_json(sess.ontology_context_json, {})
    warnings = loads_json(sess.warnings_json, [])
    candidates = loads_json(sess.candidates_json, [])
    selected_ids = loads_json(sess.selected_candidate_ids_json, [])
    plans = loads_json(sess.plans_json, [])

    lc_messages: List[Any] = []
    if chat_history:
        for m in [m for m in chat_history if m.step == "vision"][-16:]:
            msg_id = f"vision_db_{m.id}" if m.id is not None else None
            lc_messages.append(
                HumanMessage(content=m.content, id=msg_id)
                if m.role == "user"
                else AIMessage(content=m.content, id=msg_id)
            )

    state: Dict[str, Any] = {
        "session_id": sess.id,
        "stage": stage,
        "profile": profile,
        "budget": budget,
        "vision_turn_count": int(vision_summary.get("turn_count") or 0),
        "vision_summary": vision_summary,
        "ontology_context": ontology_context,
        "warnings": warnings,
        "candidates": candidates,
        "selected_candidate_ids": selected_ids,
        "plans": plans,
        "active_plan_index": sess.active_plan_index,
        "policy_checklist": loads_json(sess.policy_checklist_json, []),
        "policy_citations": loads_json(sess.policy_citations_json, []),
        "budget_retry_count": 0,
    }
    if lc_messages and stage in ("recommend_candidates", "vision_chat"):
        state["messages"] = lc_messages
    if chat_history and stage == "counselor_report":
        state["chat_history"] = [
            {"step": m.step, "role": m.role, "content": m.content}
            for m in chat_history
        ]
    if extra:
        state.update(extra)
    return state


def _stage_config(sess: PlanSession, stage: str) -> Dict[str, Any]:
    config = build_runnable_config(
        session_id=sess.id,
        intent_stage=stage,
        sigungu_code=sess.sigungu_code or None,
        disability_code=sess.primary_disability or None,
    )
    if not settings.production:
        run_id = uuid4()
        config["run_id"] = run_id
        config["callbacks"] = [DemoTraceCallback(sess.id, stage, run_id)]
    return config


async def run_agent_stage(
    sess: PlanSession,
    stage: str,
    chat_history: List[ChatMessage] | None = None,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Run the compiled LangGraph app asynchronously with LangSmith metadata."""
    graph = get_planable_graph()
    input_state = hydrate_agent_state(sess, stage, chat_history=chat_history, extra=extra)
    return await graph.ainvoke(input_state, config=_stage_config(sess, stage))


async def stream_recommendation(sess: PlanSession) -> AsyncIterator[tuple[str, Dict[str, Any]]]:
    stage = "recommend_candidates"
    input_state = hydrate_agent_state(sess, stage, chat_history=list(sess.messages))
    async for mode, data in get_planable_graph().astream(
        input_state, config=_stage_config(sess, stage), stream_mode=["updates", "values"],
    ):
        yield mode, data


def sse_event(event_name: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event_name}\ndata: {payload}\n\n"
