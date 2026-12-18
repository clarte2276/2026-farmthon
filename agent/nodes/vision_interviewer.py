"""Step 02 Node: Multi-turn Easy-Read Vision Interviewer (OpenRouter + fallback)."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.prompts import VISION_INTERVIEWER_SYSTEM_PROMPT
from agent.state import PlanableAgentState, VisionTurnOutput

logger = logging.getLogger(__name__)

KEYWORD_DICTIONARY: List[str] = [
    "바리스타", "커피", "카페", "자격증", "취업", "일자리", "직장", "면접",
    "운동", "건강", "수영", "요가", "산책", "걷기", "댄스",
    "친구", "모임", "사람", "관계", "소통", "말하기",
    "컴퓨터", "코딩", "영상", "사진", "미술", "그림", "음악", "악기", "공예",
    "요리", "베이킹", "원예", "자립", "독립", "돈", "경제",
    "외출", "이동", "여행", "문화", "영화", "공연",
    "휠체어", "보조기기", "점자", "보청기", "의사소통", "키보드",
]

FALLBACK_FOLLOWUPS = [
    "정말 멋진 생각이에요! 그 일을 하게 되면 어떤 하루를 보내고 있을 것 같나요?",
    "듣기만 해도 설레네요. 그 모습에 가까워지려면 지금 가장 필요한 게 무엇일까요? (예: 배우기, 보조기기, 이동 도움)",
    "좋은 방향이에요! 함께하고 싶은 사람이나 꼭 가 보고 싶은 곳이 있나요?",
    "소중한 이야기를 들려주셔서 고마워요! 지금까지 말씀하신 내용을 바탕으로 딱 맞는 활동과 보조기기 후보를 찾아볼 준비가 되었어요. 아래 '활동 후보 찾기' 버튼을 눌러 볼까요?",
]


def _extract_keywords_rule_based(text: str, existing: List[str]) -> List[str]:
    found = list(existing)
    for kw in KEYWORD_DICTIONARY:
        if kw in text and kw not in found:
            found.append(kw)
    return found


def vision_interviewer_node(state: PlanableAgentState) -> Dict[str, Any]:
    user_text = (state.get("user_message") or "").strip()
    if not user_text and state.get("messages"):
        last = state["messages"][-1]
        user_text = getattr(last, "content", "") if hasattr(last, "content") else str(last)

    turn = int(state.get("vision_turn_count") or 0) + 1
    summary = dict(state.get("vision_summary") or {})
    keywords: List[str] = _extract_keywords_rule_based(user_text, list(summary.get("keywords") or []))
    goals: List[str] = list(summary.get("goals") or [])
    needs: List[str] = list(summary.get("needs") or [])

    profile = state.get("profile") or {}
    onto_ctx = state.get("ontology_context") or {}

    reply = ""
    ready = turn >= 3

    if has_valid_openrouter_key():
        try:
            llm = get_openrouter_llm(temperature=0.4, streaming=False).with_structured_output(VisionTurnOutput)
            context_note = json.dumps(
                {
                    "turn": turn,
                    "region": profile.get("sigungu") or profile.get("sido", ""),
                    "is_pilot_2026": onto_ctx.get("is_pilot_2026_r1", False),
                    "disability": profile.get("primary_disability", ""),
                    "is_coverage_gap_r7": bool(onto_ctx.get("coverage_gap_disabilities")),
                    "existing_keywords": keywords,
                },
                ensure_ascii=False,
            )
            history_msgs: List[Any] = [
                SystemMessage(content=f"{VISION_INTERVIEWER_SYSTEM_PROMPT}\n\n[이용자 맥락]\n{context_note}")
            ]
            prior_msgs = list(state.get("messages") or [])[-8:]
            for m in prior_msgs:
                if isinstance(m, (HumanMessage, AIMessage)):
                    history_msgs.append(m)
                elif isinstance(m, dict):
                    role = m.get("role", "user")
                    history_msgs.append(
                        HumanMessage(content=m.get("content", ""))
                        if role == "user"
                        else AIMessage(content=m.get("content", ""))
                    )
            if user_text:
                last_hist = history_msgs[-1] if len(history_msgs) > 1 else None
                if not (isinstance(last_hist, HumanMessage) and last_hist.content.strip() == user_text):
                    history_msgs.append(HumanMessage(content=user_text))

            out: VisionTurnOutput | None = llm.invoke(history_msgs)
            if out is not None:
                reply = (out.reply or "").strip()
                for kw in out.keywords:
                    if kw and kw not in keywords:
                        keywords.append(kw)
                for g in out.goals:
                    if g and g not in goals:
                        goals.append(g)
                for n in out.needs:
                    if n and n not in needs:
                        needs.append(n)
                ready = bool(out.ready_for_candidates or turn >= 4)
        except Exception as exc:
            logger.warning("OpenRouter vision_interviewer fallback (%s)", type(exc).__name__)

    if not reply:
        idx = min(turn - 1, len(FALLBACK_FOLLOWUPS) - 1)
        reply = FALLBACK_FOLLOWUPS[idx]
        if user_text and len(goals) < 3:
            goals.append(user_text[:60])
        if turn >= 3 and keywords:
            reply = (
                f"말씀해 주신 '{', '.join(keywords[:3])}' 이야기가 정말 좋아요! "
                + ("이제 맞춤 활동과 보조기기 후보를 찾아볼 준비가 되었어요. 아래 버튼을 눌러 볼까요?" if turn >= 4 else reply)
            )
        ready = turn >= 3

    new_summary = {
        "keywords": keywords[:12],
        "goals": goals[:5],
        "needs": needs[:5],
        "ready_for_candidates": ready,
        "turn_count": turn,
    }

    return {
        "messages": [
            HumanMessage(content=user_text, id=f"vision_u_{turn}"),
            AIMessage(content=reply, id=f"vision_a_{turn}"),
        ],
        "vision_turn_count": turn,
        "vision_summary": new_summary,
        "assistant_reply": reply,
    }
