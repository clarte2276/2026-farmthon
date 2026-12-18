"""Step 04 Nodes: plan_composer (3 combinations) + budget_guard (self-correction loop)."""

from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.prompts import PLAN_COMPOSER_SYSTEM_PROMPT
from agent.state import ComposedPlansOutput, PlanableAgentState

logger = logging.getLogger(__name__)


def _plan_total_cost(plan: Dict[str, Any]) -> int:
    return sum(int(it.get("unit_price", 0)) * int(it.get("count", 0)) for it in plan.get("items", []))


def _deterministic_compose(selected: List[Dict[str, Any]], target_budget: int) -> List[Dict[str, Any]]:
    n = len(selected)

    def make_plan(name: str, strategy: str, desc: str, weights: List[float], fill_ratio: float) -> Dict[str, Any]:
        cap = max(0, int(target_budget * fill_ratio))
        paid_indices = [i for i, c in enumerate(selected) if int(c.get("unit_price", 0)) > 0]
        paid_w_sum = sum(weights[i] for i in paid_indices) or 1.0

        items: List[Dict[str, Any]] = []
        used = 0
        for i, cand in enumerate(selected):
            unit = int(cand.get("unit_price", 0))
            if unit <= 0:
                cnt = 1
            elif cand.get("source_type") == "assistive_device":
                cnt = 1 if (used + unit <= cap) else 0
            else:
                alloc = cap * (weights[i] / paid_w_sum)
                cnt = max(0, math.floor(alloc / unit))
                if cnt == 0 and used + unit <= cap:
                    cnt = 1
            # Strictly enforce cap
            while cnt > 0 and (used + cnt * unit) > cap:
                cnt -= 1
            used += cnt * unit
            items.append({
                "candidate_id": cand["id"],
                "title": cand["title"],
                "source_type": cand["source_type"],
                "unit_price": unit,
                "count": cnt,
                "unit_label": cand.get("unit_label", "회"),
                "ontology_badges": list(cand.get("ontology_badges") or []),
            })

        # Fill remaining budget gently for non-device paid items if under-utilized
        for idx in paid_indices:
            cand = selected[idx]
            unit = int(cand.get("unit_price", 0))
            if cand.get("source_type") == "assistive_device" or unit <= 0:
                continue
            while used + unit <= cap:
                items[idx]["count"] += 1
                used += unit
                if strategy == "light":
                    break

        tags = list(dict.fromkeys(c.get("category", "활동") for c in selected))[:3]
        gains = [c.get("expected_gain") or f"{c['title']}으로 일상에 활력을 더해요." for c in selected[:2]]
        return {
            "name": name,
            "strategy": strategy,
            "description": desc,
            "tags": tags,
            "items": items,
            "expected_changes": gains,
            "total_cost": used,
            "remaining_budget": target_budget - used,
            "usage_pct": round((used / target_budget) * 100, 1) if target_budget > 0 else 0.0,
        }

    eq = [1.0] * n
    focus = [float(n + 1) if i == 0 else 1.0 for i in range(n)]
    first_title = selected[0]["title"]

    return [
        make_plan(
            "골고루 균형 있게",
            "balanced",
            f"고른 항목 {n}가지를 비슷한 비중으로 알차게 담았어요.",
            eq,
            0.92,
        ),
        make_plan(
            f"{first_title} 중심",
            "focused",
            f"{first_title}에 예산을 집중하고 나머지를 든든히 곁들였어요.",
            focus,
            0.92,
        ),
        make_plan(
            "가볍게 시작하기",
            "light",
            "희망 예산의 60% 이내만 사용해 여유 예산을 넉넉히 남겨요.",
            eq,
            0.60,
        ),
    ]


def plan_composer_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Compose 3 budget-safe plans (balanced, focused, light 60%)."""
    candidates = state.get("candidates") or []
    selected_ids = state.get("selected_candidate_ids") or []
    cand_by_id = {c["id"]: c for c in candidates}
    selected = [cand_by_id[cid] for cid in selected_ids if cid in cand_by_id]
    if not selected:
        selected = candidates[:3]

    budget = state.get("budget") or {}
    target_budget = int(budget.get("target_budget") or budget.get("total_limit") or 1_000_000)
    retry = int(state.get("budget_retry_count") or 0)

    plans: List[Dict[str, Any]] = []

    if has_valid_openrouter_key() and selected and retry < 2:
        try:
            llm = get_openrouter_llm(temperature=0.2, streaming=False, reasoning=True).with_structured_output(
                ComposedPlansOutput
            )
            prompt_payload = {
                "target_budget": target_budget,
                "retry_attempt": retry,
                "previous_overflow": state.get("budget_overflow_amount", 0),
                "selected_candidates": [
                    {
                        "candidate_id": c["id"],
                        "title": c["title"],
                        "category": c.get("category"),
                        "source_type": c["source_type"],
                        "unit_price": c["unit_price"],
                        "unit_label": c.get("unit_label", "회"),
                        "ontology_badges": c.get("ontology_badges", []),
                    }
                    for c in selected
                ],
            }
            out: ComposedPlansOutput = llm.invoke([
                SystemMessage(content=PLAN_COMPOSER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(prompt_payload, ensure_ascii=False)),
            ])
            for p in out.plans:
                pd = p.model_dump()
                # Lock unit_price & ontology_badges to verified candidates
                for it in pd["items"]:
                    orig = cand_by_id.get(it["candidate_id"])
                    if orig:
                        it["unit_price"] = int(orig["unit_price"])
                        it["ontology_badges"] = list(orig.get("ontology_badges") or [])
                cost = _plan_total_cost(pd)
                pd["total_cost"] = cost
                pd["remaining_budget"] = target_budget - cost
                pd["usage_pct"] = round((cost / target_budget) * 100, 1) if target_budget > 0 else 0.0
                plans.append(pd)
        except Exception as exc:
            logger.warning("OpenRouter plan_composer fallback triggered: %s", exc)

    if len(plans) != 3 or (retry > 0 and any(_plan_total_cost(p) > target_budget for p in plans)):
        plans = _deterministic_compose(selected, target_budget)

    return {
        "plans": plans,
        "active_plan_index": 0,
        "assistant_reply": "희망 예산에 맞춰 균형형·핵심중심형·가볍게 시작하기(60%) 3가지 조합을 만들었어요.",
    }


def budget_guard_node(state: PlanableAgentState) -> Dict[str, Any]:
    """Verify all plans (or active plan in modify_plan) stay within target_budget."""
    budget = state.get("budget") or {}
    target_budget = int(budget.get("target_budget") or budget.get("total_limit") or 1_000_000)
    plans = list(state.get("plans") or [])
    stage = state.get("stage", "compose_plans")
    retry = int(state.get("budget_retry_count") or 0)
    warnings = [w for w in (state.get("warnings") or []) if w.get("code") != "BUDGET_EXCEEDED"]

    max_overflow = 0
    for idx, p in enumerate(plans):
        cost = _plan_total_cost(p)
        p["total_cost"] = cost
        p["remaining_budget"] = target_budget - cost
        p["usage_pct"] = round((cost / target_budget) * 100, 1) if target_budget > 0 else 0.0

        check_this = (stage == "compose_plans") or (idx == int(state.get("active_plan_index") or 0))
        if check_this and cost > target_budget:
            max_overflow = max(max_overflow, cost - target_budget)

    valid = max_overflow == 0
    if not valid:
        warnings.append({
            "code": "BUDGET_EXCEEDED",
            "level": "error",
            "title": "예산 초과 안내",
            "message": f"희망 예산을 {max_overflow:,}원 넘었어요. 횟수를 줄여야 다음으로 넘어갈 수 있어요.",
        })

    return {
        "plans": plans,
        "budget_valid": valid,
        "budget_overflow_amount": max_overflow,
        "budget_retry_count": retry + (0 if valid else 1),
        "warnings": warnings,
    }
