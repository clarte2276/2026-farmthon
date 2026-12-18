"""Recognize a plan edit in Korean; keep prices and all quantity changes in code."""

from __future__ import annotations

import copy
import hashlib
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.candidate_recommender import ACTIVITY_CATALOG
from agent.nodes.supervisor import make_trace
from agent.plan_rules import apply_counts, item_price, limit_counts, plan_item, plan_months, total_cost
from agent.presentation import plain_text
from agent.prompts import PLAN_MODIFIER_SYSTEM_PROMPT
from agent.state import ActivityTitleOutput, PlanableAgentState
from agent.tools import get_target_budget

logger = logging.getLogger(__name__)
_KOREAN_NUMS = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4,
                "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_QUANTITY = r"(\d+|" + "|".join(_KOREAN_NUMS) + r")\s*(?:번|회|개|대|수업|체험|외출)"
_ORDINALS = (r"첫\s*번째|첫째", r"두\s*번째|둘째", r"세\s*번째|셋째", r"네\s*번째|넷째")
_ADD = re.compile(r"추가|새로\s*넣|넣어")
_GENERIC = {"항목", "계획", "수업", "교육", "자격증", "지원", "활동", "준비", "체험", "모임"}


def _name_key(value: str) -> str:
    return re.sub(r"[^\w가-힣]", "", value.casefold())


def _title_keys(title: str) -> set[str]:
    return {_name_key(title), _name_key(title.split("(", 1)[0])} - {""}


def _quantity(match: re.Match[str] | None, default: int = 1) -> int:
    if not match:
        return default
    number = match[1]
    return min(int(number), 100_000) if number.isdecimal() else _KOREAN_NUMS[number]


def _ordinal(text: str) -> tuple[int | None, str]:
    match = re.search(r"(\d+)\s*(?:번째|번\s*항목)", text)
    if match:
        return int(match[1]) - 1, text[:match.start()] + " " + text[match.end():]
    for i, pattern in enumerate(_ORDINALS):
        match = re.search(pattern, text)
        if match:
            return i, text[:match.start()] + " " + text[match.end():]
    return None, text


def _existing_item(items: list[dict[str, Any]], title: str) -> int | None:
    wanted = _name_key(title)
    return next((i for i, item in enumerate(items) if wanted in _title_keys(item["title"])), None)


def _find_item(items: list[dict[str, Any]], request: str, ordinal: int | None) -> int | None:
    if ordinal is not None:
        return ordinal if 0 <= ordinal < len(items) else None
    clean = _name_key(request)
    names = [(len(key), i) for i, it in enumerate(items) for key in _title_keys(it["title"]) if key in clean]
    if names:
        return max(names)[1]
    word_scores = [sum(t in request for t in set(re.findall(r"[\w가-힣]{2,}", it["title"])) - _GENERIC) for it in items]
    high = max(word_scores, default=0)
    return word_scores.index(high) if high and word_scores.count(high) == 1 else None


def _requested_title(text: str) -> str:
    before = _ADD.split(text, maxsplit=1)[0]
    before = re.sub(r"^(?:그리고|또|새\s*활동으로|이번에는|계획에)\s+", "", before.strip())
    before = re.sub(_QUANTITY + r"\s*(?:를|을|만)?\s*$", "", before)
    name = " ".join(plain_text(before).split()).strip(" .,?!\"'·")
    name = re.sub(r"(?:을|를|도)\s*$", "", name).strip()
    if not 2 <= len(name) <= 80 or name in _GENERIC or name == "횟수":
        return ""
    return name


def _suggest_title(request: str) -> str:
    try:
        out = get_openrouter_llm(streaming=False, max_output_tokens=256).with_structured_output(ActivityTitleOutput).invoke([
            SystemMessage(content=PLAN_MODIFIER_SYSTEM_PROMPT), HumanMessage(content=request),
        ])
        # Accept only a name actually spoken by the user, never an invented title or price.
        name = " ".join(plain_text(out.title if out else "").split())
        return name if 2 <= len(name) <= 80 and name in request and name not in _GENERIC else ""
    except Exception as exc:
        logger.warning("OpenRouter activity title unavailable (%s)", type(exc).__name__)
        return ""


def _new_item(title: str) -> dict[str, Any]:
    key = _name_key(title)
    catalog = next((c for c in ACTIVITY_CATALOG if key in _title_keys(c["title"])), None)
    if catalog:
        return plan_item({**catalog, "source_type": "activity"})
    return plan_item({
        "id": "custom_" + hashlib.sha256(key.encode()).hexdigest()[:16],
        "title": title, "source_type": "activity", "unit_price": None,
        "unit_label": "체험" if "체험" in title else "수업" if "수업" in title or "자격증" in title else "회",
    })


def plan_modifier_node(state: PlanableAgentState) -> dict[str, Any]:
    plans = copy.deepcopy(state.get("plans") or [])
    idx = int(state.get("active_plan_index") or 0)
    if not 0 <= idx < len(plans):
        return {"assistant_reply": "조정할 조합이 없어요.", "response_source": "local_rules"}
    plan = plans[idx]
    items = plan.setdefault("items", [])
    budget = state.get("budget") or {}
    months, target = plan_months(budget), get_target_budget(budget)
    counts = state.get("current_counts")
    counts = counts if counts is not None and len(counts) == len(items) else [int(it.get("count") or 0) for it in items]
    base = list(counts)
    requested = limit_counts(items, months, base)
    req = state.get("modification_request") or ""
    ordinal, text = _ordinal(req)
    selected = None
    added = False
    source = "local_rules"
    fit = any(k in req for k in ("예산에 맞", "예산 안", "초과 줄", "자동 조정"))

    if fit:
        cost = total_cost([{**item, "count": count} for item, count in zip(items, requested)])
        for i in sorted(range(len(items)), key=lambda j: item_price(items[j]) or 0, reverse=True):
            unit = item_price(items[i]) or 0
            if cost <= target:
                break
            if unit:
                move = min(requested[i], (cost - target + unit - 1) // unit)
                requested[i] -= move
                cost -= move * unit
    elif _ADD.search(text) and ordinal is None:
        title = _requested_title(text)
        if not title and not re.search(_QUANTITY, text) and has_valid_openrouter_key():
            title = _suggest_title(req)
            if title:
                source = "openrouter"
        if title:
            selected = _existing_item(items, title)
            if selected is None and len(items) < 64:
                items.append(_new_item(title))
                selected, added = len(items) - 1, True
                requested.append(0)
                base.append(0)
    else:
        selected = _find_item(items, text, ordinal)

    if selected is not None:
        delta = _quantity(re.search(_QUANTITY, text))
        exact = re.search(_QUANTITY + r"\s*(?:으로|로)", text)
        if any(k in text for k in ("빼", "없애", "제외", "안 할")) or re.search(r"(?<!\d)0\s*회", text):
            requested[selected] = 0
        elif exact:
            requested[selected] = _quantity(exact)
        elif any(k in text for k in ("줄", "덜", "적게", "감소", "낮")):
            requested[selected] = max(0, requested[selected] - delta)
        elif added or any(k in text for k in ("더", "추가", "늘", "많이", "넣")):
            requested[selected] += delta

    final = apply_counts(items, months, requested)
    if added:
        title = items[selected]["title"]
        explanation = f"‘{title}’을(를) 새 항목으로 넣었어요."
        if item_price(items[selected]) is None:
            explanation += " 비용 확인이 필요해요. 확인되기 전까지 예산 합계에는 넣지 않아요."
    elif selected is not None:
        title = items[selected]["title"]
        explanation = (f"‘{title}’을(를) {final[selected]}{items[selected].get('unit_label') or '회'}로 바꿨어요."
                       if final[selected] != base[selected] else f"‘{title}’ 횟수는 그대로 두었어요.")
    elif fit:
        explanation = "희망 예산을 넘지 않도록 비용이 큰 항목부터 횟수를 줄였어요." if final != base else "이미 희망 예산 안에 있어요."
    else:
        explanation = "어떤 항목을 바꿀지 이름이나 번호를 알려 주세요. 새 활동은 ‘정보처리기사 자격증 추가’처럼 적어 주세요."
    if final != requested:
        explanation += " 계획 기간에 맞는 횟수로 정리했어요. 이동 도움은 함께 하는 활동 수까지만 넣어요."
    plan["last_changed_indices"] = [i for i, count in enumerate(final) if count != base[i] or (added and i == selected)]
    return {
        "active_agent": "plan_modifier",
        "next_agent": "budget_guard",
        "plans": plans, "current_counts": final, "assistant_reply": explanation, "response_source": source,
        "agent_trace": [
            make_trace(
                agent="plan_modifier",
                decision=f"수정 요청 반영 (변경 항목 {len(plan['last_changed_indices'])}건, 신규 추가={added}) -> 예산 검증 전달",
                handoff_to="budget_guard",
                details={"changed_indices": plan["last_changed_indices"], "added": added, "response_source": source},
            )
        ],
    }
