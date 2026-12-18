"""LangGraph invocation wrapper with LangSmith metadata, DB hydration, rate limiting, and SSE helpers."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List

from fastapi import HTTPException, status
from langchain_core.messages import AIMessage, HumanMessage

from agent.config import build_runnable_config
from agent.graph import get_planable_graph
from back.config import settings
from back.models.session import ChatMessage, PlanSession

# shortcut: in-memory per-session rate limiter; upgrade to Redis sliding window when scaling to multiple uvicorn workers
_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)


def check_rate_limit(session_id: str) -> None:
    now = time.monotonic()
    bucket = _RATE_BUCKETS[session_id]
    while bucket and (now - bucket[0]) > 60.0:
        bucket.popleft()
    if len(bucket) >= settings.agent_rate_limit_per_min:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error_code": "RATE_LIMITED",
                "message": "잠시 요청이 너무 많아요. 1분 뒤에 다시 시도해 주세요.",
            },
        )
    bucket.append(now)


def _loads(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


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
        "secondary_disabilities": _loads(sess.secondary_disabilities_json, []),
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
    budget = _loads(sess.budget_json, {})
    vision_summary = _loads(sess.vision_summary_json, {})
    ontology_context = _loads(sess.ontology_context_json, {})
    warnings = _loads(sess.warnings_json, [])
    candidates = _loads(sess.candidates_json, [])
    selected_ids = _loads(sess.selected_candidate_ids_json, [])
    plans = _loads(sess.plans_json, [])

    lc_messages: List[Any] = []
    if chat_history:
        for m in chat_history:
            if m.step == "vision":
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
        "policy_citations": _loads(sess.policy_citations_json, []),
        "budget_retry_count": 0,
    }
    if lc_messages and stage in ("recommend_candidates", "vision_chat"):
        state["messages"] = lc_messages
    if extra:
        state.update(extra)
    return state


async def run_agent_stage(
    sess: PlanSession,
    stage: str,
    chat_history: List[ChatMessage] | None = None,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Run the compiled LangGraph app asynchronously with LangSmith metadata."""
    graph = get_planable_graph()
    config = build_runnable_config(
        session_id=sess.id,
        intent_stage=stage,
        sigungu_code=sess.sigungu_code or None,
        disability_code=sess.primary_disability or None,
    )
    # Only hydrate messages from DB when MemorySaver checkpoint has no history yet (prevents add_messages duplication)
    existing = await graph.aget_state(config)
    has_checkpoint_msgs = bool(existing and existing.values and existing.values.get("messages"))
    input_state = hydrate_agent_state(
        sess,
        stage,
        chat_history=None if has_checkpoint_msgs else chat_history,
        extra=extra,
    )
    return await graph.ainvoke(input_state, config=config)


def sse_event(event_name: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event_name}\ndata: {payload}\n\n"
