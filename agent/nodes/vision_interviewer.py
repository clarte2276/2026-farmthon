"""Short, practical replies grounded in what the user has actually said."""

from __future__ import annotations

import logging
import re
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.supervisor import make_trace
from agent.presentation import plain_text
from agent.prompts import VISION_INTERVIEWER_SYSTEM_PROMPT
from agent.state import PlanableAgentState, VisionTurnOutput

logger = logging.getLogger(__name__)

KEYWORDS = (
    "배드민턴", "바리스타", "커피", "카페", "정보처리기사", "자격증", "시험", "취업", "일자리", "직장", "면접",
    "운동", "건강", "수영", "요가", "산책", "걷기", "댄스", "친구", "모임", "관계", "소통", "말하기",
    "컴퓨터", "코딩", "영상", "사진", "전시", "미술", "그림", "음악", "악기", "공예", "요리", "베이킹", "원예",
    "자립", "독립", "경제", "외출", "이동", "여행", "문화", "영화", "공연", "휠체어", "보조기기", "점자", "보청기",
)
OPEN_QUESTION = re.compile(r"(?:또|다른|그\s*밖에).{0,25}(?:뭘|뭐|무엇|좋을|할까|추천|있을)|(?:뭘|뭐|무엇을)\s*(?:하면|해\s*보면|할까|할\s*수)")
EXPERIENCE = re.compile(r"처음|초보|안\s*(?:쳐|해)\s*봤|(?:쳐|해)\s*(?:봤|본\s*적)|경험이?\s*(?:있|없)")
COMPANY = re.compile(r"혼자|친구|함께|같이|모임")


def _dialogue_history(messages: list[Any], current_user_text: str) -> list[HumanMessage | AIMessage]:
    """Convert recent vision messages into LangChain HumanMessage/AIMessage turns for the LLM."""
    turns: list[HumanMessage | AIMessage] = []
    for m in messages[-12:]:
        if isinstance(m, HumanMessage):
            content = str(m.content or "").strip()
            if content:
                turns.append(HumanMessage(content=content))
        elif isinstance(m, AIMessage):
            content = str(m.content or "").strip()
            if content:
                turns.append(AIMessage(content=content))
        elif isinstance(m, dict):
            content = str(m.get("content") or "").strip()
            if not content:
                continue
            role = m.get("role")
            if role == "user":
                turns.append(HumanMessage(content=content))
            elif role == "assistant":
                turns.append(AIMessage(content=content))
    if turns and isinstance(turns[-1], HumanMessage) and turns[-1].content == current_user_text:
        turns.pop()
    return turns[-10:]


def _user_history(messages: list[Any]) -> list[str]:
    return [str(m.content if isinstance(m, HumanMessage) else m.get("content", ""))
            for m in messages if isinstance(m, HumanMessage) or (isinstance(m, dict) and m.get("role") == "user")]


def _last_topic(messages: list[str]) -> str:
    # Prefer a named activity over words such as '모임' when both are in the same turn.
    for message in reversed(messages):
        for kw in KEYWORDS:
            if kw in message:
                return kw
    return ""


def _suggest_next(topic: str) -> str:
    if topic == "배드민턴":
        return "아까 말한 배드민턴을 한 번 체험해 보거나, 같이 칠 사람을 찾아보면 어때요?"
    if topic == "자격증":
        return "먼저 관심 있는 자격증을 정해 볼까요? 이름을 정하면 어떤 공부가 필요한지 함께 찾아볼 수 있어요."
    if topic in {"바리스타", "커피", "카페"}:
        return f"말씀하신 {topic}에 대해 초보자 수업이나 짧은 체험부터 알아보면 어때요?"
    if topic in {"친구", "모임", "관계"}:
        return "친구와 부담 없이 자주 만날 수 있는 짧은 모임부터 정해 보면 어때요? 함께 하고 싶은 일을 하나 골라 봐도 좋아요."
    if topic in {"사진", "전시"}:
        return "가까운 곳에서 사진을 몇 장 찍고 마음에 드는 사진을 모아 보면 어때요? 작은 전시를 준비하는 첫걸음이 될 수 있어요."
    if topic:
        return f"말씀하신 {topic}에 대해 처음 참여할 수 있는 수업이나 체험이 있는지 알아보면 어때요?"
    return "배워 보고 싶은 일이나 사람들과 같이 해 보고 싶은 일이 있나요? 하나만 골라도 같이 계획해 볼 수 있어요."


def _practical_reply(user_text: str, history: list[str]) -> str | None:
    if OPEN_QUESTION.search(user_text):
        return _suggest_next(_last_topic([*history, user_text]))
    latest = _last_topic([user_text])
    prior = _last_topic(history)
    if "배드민턴" in user_text or (prior == "배드민턴" and latest in {"", "친구", "모임"}
                                and (EXPERIENCE.search(user_text) or COMPANY.search(user_text))):
        last_mention = next((i for i in range(len(history) - 1, -1, -1) if "배드민턴" in history[i]), None)
        relevant = history[last_mention:] if prior == "배드민턴" and last_mention is not None else []
        facts = " ".join([*relevant[-4:], user_text])
        if not EXPERIENCE.search(facts):
            return "배드민턴을 쳐 본 적이 있나요? 처음이라면 라켓 쥐는 법부터 배울 수 있는 곳을 같이 찾아봐요."
        if not COMPANY.search(facts):
            return "혼자 연습하고 싶으세요, 아니면 같이 칠 사람을 찾아볼까요?"
        return "처음에는 가까운 체육관에서 가볍게 한 번 쳐 보고, 잘 맞으면 꾸준히 참여해 봐요."
    if "자격증" in user_text and not re.search(
        r"바리스타|정보처리|운전|요리|제과|제빵|컴퓨터|요양보호|기사|기능사|급\b|it|코딩|개발|프로그래밍|데이터|네트워크|보안",
        user_text,
        re.IGNORECASE,
    ) and not any("자격증" in h for h in history):
        return "자격증을 준비하고 싶으시군요. 어떤 자격증을 따고 싶으세요?"
    return None


def _grounded_reply(reply: str, evidence: str) -> bool:
    # Do not turn the assistant's own previous suggestions into facts or reuse stock questions.
    evidence_lower = evidence.casefold()
    reply_lower = reply.casefold()
    unmentioned = any(topic in reply_lower and topic not in evidence_lower for topic in ("바리스타", "카페", "커피", "배드민턴"))
    return bool(reply and not unmentioned and not re.search(r"어떤\s*하루|하루를\s*보내|(?:상상|꿈꾸는).{0,12}하루", reply))


def _is_grounded_item(value: str, evidence_lower: str) -> bool:
    clean = value.strip()
    if not 1 < len(clean) <= 80:
        return False
    low = clean.casefold()
    if any(topic in low and topic not in evidence_lower for topic in ("바리스타", "카페", "커피", "배드민턴")):
        return False
    if low in evidence_lower:
        return True
    tokens = re.findall(r"[A-Za-z0-9가-힣]{2,}", low)
    return any(tok in evidence_lower for tok in tokens)


def vision_interviewer_node(state: PlanableAgentState) -> dict[str, Any]:
    raw_messages = list(state.get("messages") or [])
    history = _user_history(raw_messages)
    user_text = (state.get("user_message") or (history[-1] if history else "")).strip()
    if history and history[-1] == user_text:
        history = history[:-1]
    turn = int(state.get("vision_turn_count") or 0) + 1
    prior_summary = state.get("vision_summary") or {}
    evidence = "\n".join([*history[-12:], user_text])
    evidence_lower = evidence.casefold()
    keywords = list(dict.fromkeys(kw for text in [user_text, *reversed(history[-12:])] for kw in KEYWORDS if kw in text))
    goals = [g for g in (prior_summary.get("goals") or []) if isinstance(g, str) and _is_grounded_item(g, evidence_lower)]
    needs = [n for n in (prior_summary.get("needs") or []) if isinstance(n, str) and _is_grounded_item(n, evidence_lower)]
    ready = turn >= 3
    source = "local_rules"
    reply: str | None = None

    # Always run the conversational LLM agent first when OpenRouter is configured.
    if has_valid_openrouter_key():
        try:
            llm = get_openrouter_llm(temperature=0.3, streaming=False, max_output_tokens=768).with_structured_output(VisionTurnOutput)
            dialogue = _dialogue_history(raw_messages, user_text)
            messages: list[Any] = [SystemMessage(content=VISION_INTERVIEWER_SYSTEM_PROMPT), *dialogue, HumanMessage(content=user_text)]
            out = llm.invoke(messages)
            candidate = " ".join(plain_text(out.reply if out else "").split())
            if _grounded_reply(candidate, evidence):
                reply, source = candidate, "openrouter"
                for v in (out.keywords or []):
                    v_clean = v.strip()
                    if 1 < len(v_clean) <= 40 and v_clean.casefold() in evidence_lower and v_clean not in keywords:
                        keywords.append(v_clean)
                for target, values in ((goals, out.goals or []), (needs, out.needs or [])):
                    for v in values:
                        v_clean = " ".join(plain_text(v).split())
                        if _is_grounded_item(v_clean, evidence_lower) and v_clean not in target:
                            target.append(v_clean)
                ready = ready or bool(out.ready_for_candidates)
        except Exception as exc:
            logger.warning("OpenRouter vision reply unavailable (%s)", type(exc).__name__)

    # Offline / fallback rules when LLM is unavailable or rejected by grounding guard.
    if not reply:
        reply = _practical_reply(user_text, history)
    if not reply:
        topic = _last_topic([*history, user_text])
        if topic and (EXPERIENCE.search(user_text) or COMPANY.search(user_text)):
            reply = _suggest_next(topic)
        elif topic:
            reply = f"{topic}에 관심이 있으시군요. 처음 배우는 곳을 찾아볼까요, 아니면 이미 해 본 일을 이어가고 싶으세요?"
        else:
            reply = "말씀해 주신 일을 해 보려면 어떤 도움이 있으면 좋을까요? 배울 곳이나 같이 할 사람부터 살펴봐도 좋아요."
    if user_text and not OPEN_QUESTION.search(user_text) and (_last_topic([user_text]) or keywords):
        short_goal = user_text[:80]
        if short_goal not in goals:
            goals.append(short_goal)

    return {
        "active_agent": "vision_interviewer",
        "next_agent": "END",
        "messages": [HumanMessage(content=user_text, id=f"vision_u_{turn}"), AIMessage(content=reply, id=f"vision_a_{turn}")],
        "vision_turn_count": turn,
        "vision_summary": {"keywords": keywords[:12], "goals": goals[-5:], "needs": needs[-5:],
                           "ready_for_candidates": ready, "turn_count": turn},
        "assistant_reply": reply, "response_source": source,
        "agent_trace": [
            make_trace(
                agent="vision_interviewer",
                decision=f"비전 대화 {turn}턴 응답 완료 (추출 키워드 {len(keywords[:12])}개, 후보 탐색 준비={ready})",
                handoff_to="END",
                details={"turn": turn, "keywords": keywords[:6], "response_source": source},
            )
        ],
    }
