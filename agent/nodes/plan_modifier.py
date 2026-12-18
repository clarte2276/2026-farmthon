"""Step 05 Node: Natural-language plan modification + re-validation via budget_guard."""

from __future__ import annotations

import copy
import json
import logging
import re
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.prompts import PLAN_MODIFIER_SYSTEM_PROMPT
from agent.state import ModifiedPlanOutput, PlanableAgentState
from agent.tools import get_target_budget

logger = logging.getLogger(__name__)

KOREAN_NUMS = {
    "한": 1, "하나": 1, "일": 1,
    "두": 2, "둘": 2, "이": 2,
    "세": 3, "셋": 3, "삼": 3,
    "네": 4, "넷": 4, "사": 4,
    "다섯": 5, "오": 5,
    "여섯": 6, "육": 6,
    "일곱": 7, "여덟": 8, "아홉": 9, "열": 10,
}


def _parse_delta(text: str) -> int:
    m = re.search(r"(\d+)\s*(?:번|회|개|대)", text)
    if m:
        return int(m.group(1))
    for word, val in KOREAN_NUMS.items():
        if re.search(rf"{word}\s*(?:번|회|개|대)", text):
            return val
    return 1


def _deterministic_modify(
    items: List[Dict[str, Any]],
    counts: List[int],
    request: str,
    target_budget: int,
) -> ModifiedPlanOutput:
    if not items:
        return ModifiedPlanOutput(counts=[], changed_indices=[], explanation="조정할 항목이 없어요.")
    new_counts = list(counts)
    changed: List[int] = []
    req = (request or "").strip()

    # Budget-fit command
    if any(k in req for k in ("예산에 맞", "예산 안", "초과 줄", "자동 조정")):
        total = sum(int(it["unit_price"]) * c for it, c in zip(items, new_counts))
        for idx in sorted(range(len(items)), key=lambda i: int(items[i]["unit_price"]), reverse=True):
            if total <= target_budget:
                break
            unit = int(items[idx]["unit_price"])
            if unit > 0 and new_counts[idx] > 0:
                remove = min(new_counts[idx], (total - target_budget + unit - 1) // unit)
                new_counts[idx] -= remove
                total -= remove * unit
                changed.append(idx)
        return ModifiedPlanOutput(
            counts=new_counts,
            changed_indices=changed,
            explanation="희망 예산 안에 들어오도록 단가가 높은 항목의 횟수를 자동으로 조정했어요.",
        )

    # Find matching item by token overlap or Korean ordinal
    target_idx = 0
    best_score = 0
    for i, it in enumerate(items):
        tokens = [t for t in re.split(r"[\s·()]+", it["title"]) if len(t) >= 2]
        score = sum(1 for t in tokens if t in req)
        if score > best_score:
            best_score = score
            target_idx = i

    if best_score == 0:
        ordinals = (r"첫\s*번째|첫째", r"두\s*번째|둘째", r"세\s*번째|셋째", r"네\s*번째|넷째")
        for idx_val, marker in enumerate(ordinals[:len(items)]):
            if re.search(marker, req):
                target_idx = idx_val
                break

    delta = _parse_delta(req)
    exact_match = re.search(r"(\d+)\s*(?:번|회|개|대)\s*(?:로|으로)", req)
    if any(k in req for k in ("빼", "없애", "제외", "안 할")) or re.search(r"(?<!\d)0\s*회", req):
        new_counts[target_idx] = 0
        changed.append(target_idx)
        expl = f"'{items[target_idx]['title']}' 항목을 0회로 제외했어요."
    elif exact_match and not any(k in req for k in ("더", "추가", "늘", "줄", "덜")):
        old = new_counts[target_idx]
        new_counts[target_idx] = max(0, int(exact_match.group(1)))
        changed.append(target_idx)
        expl = f"'{items[target_idx]['title']}'을(를) {old}회에서 {new_counts[target_idx]}회로 바꿨어요."
    elif any(k in req for k in ("줄", "덜", "적게", "감소", "낮")):
        old = new_counts[target_idx]
        new_counts[target_idx] = max(0, old - delta)
        changed.append(target_idx)
        expl = f"'{items[target_idx]['title']}'을(를) {old}회에서 {new_counts[target_idx]}회로 줄였어요."
    else:
        old = new_counts[target_idx]
        new_counts[target_idx] = old + delta
        changed.append(target_idx)
        expl = f"'{items[target_idx]['title']}'을(를) {old}회에서 {new_counts[target_idx]}회로 늘렸어요."

    return ModifiedPlanOutput(counts=new_counts, changed_indices=changed, explanation=expl)


def plan_modifier_node(state: PlanableAgentState) -> Dict[str, Any]:
    plans = copy.deepcopy(state.get("plans") or [])
    idx = int(state.get("active_plan_index") or 0)
    if not plans or idx >= len(plans):
        return {"assistant_reply": "수정할 계획 조합을 찾지 못했어요."}

    plan = plans[idx]
    items = plan.get("items") or []
    current_counts = state.get("current_counts")
    if current_counts and len(current_counts) == len(items):
        base_counts = [max(0, int(c)) for c in current_counts]
    else:
        base_counts = [int(it.get("count", 0)) for it in items]

    req = (state.get("modification_request") or "").strip()
    target_budget = get_target_budget(state.get("budget") or {})

    result: ModifiedPlanOutput | None = None
    if has_valid_openrouter_key() and req:
        try:
            llm = get_openrouter_llm(temperature=0.1, streaming=False, max_output_tokens=1024).with_structured_output(ModifiedPlanOutput)
            payload = {
                "target_budget": target_budget,
                "request": req,
                "items": [
                    {
                        "index": i,
                        "title": it["title"],
                        "unit_price": it["unit_price"],
                        "current_count": base_counts[i],
                    }
                    for i, it in enumerate(items)
                ],
            }
            cand_out: ModifiedPlanOutput | None = llm.invoke([
                SystemMessage(content=PLAN_MODIFIER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ])
            if cand_out is not None and len(cand_out.counts) == len(items):
                result = cand_out
        except Exception as exc:
            logger.warning("OpenRouter plan_modifier fallback (%s)", type(exc).__name__)

    source = "openrouter" if result is not None else "local_rules"
    if result is None:
        result = _deterministic_modify(items, base_counts, req, target_budget)

    actual_changed: List[int] = []
    for i, it in enumerate(items):
        updated_cnt = max(0, int(result.counts[i]))
        if updated_cnt != base_counts[i]:
            actual_changed.append(i)
        it["count"] = updated_cnt

    plan["last_changed_indices"] = actual_changed
    plans[idx] = plan

    return {
        "plans": plans,
        "current_counts": [it["count"] for it in items],
        "assistant_reply": result.explanation,
        "response_source": source,
    }
