"""Create three realistic plans and check their quantities and budget in code."""

from __future__ import annotations

import copy
import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.supervisor import make_trace
from agent.plan_rules import apply_counts, count_kind, item_price, limit_counts, plan_item, plan_months, update_totals
from agent.presentation import plain_text
from agent.prompts import PLAN_COMPOSER_SYSTEM_PROMPT
from agent.state import PlanNotesOutput, PlanableAgentState
from agent.tools import get_target_budget

logger = logging.getLogger(__name__)
_QUANTITATIVE_NOTE = re.compile(r"\d|비용|예산|수급|승인|지원받|매주|매달|차례|원(?:으로|을|입니다)|[번회](?:씩|만|이나|[\s.!?]|$)")


def _deterministic_compose(selected: list[dict[str, Any]], target: int, months: int) -> list[dict[str, Any]]:
    if not selected:
        return []

    def make_plan(name: str, strategy: str, desc: str, cap: int) -> dict[str, Any]:
        items = [plan_item(c) for c in selected]
        kinds = [count_kind(item) for item in items]
        desired = []
        for i, (item, kind) in enumerate(zip(items, kinds)):
            focus = strategy == "focused" and i == 0
            if kind == "mobility":
                desired.append(months * (2 if strategy == "light" else 4))
            elif kind == "experience":
                desired.append(2 if focus else 1)
            elif kind == "single" or item_price(item) is None:
                desired.append(1)
            else:
                desired.append(months * (4 if focus else 2 if strategy == "balanced" else 1))
        desired = limit_counts(items, months, desired)
        used = 0
        counts = [0] * len(items)
        activities = [i for i, kind in enumerate(kinds) if kind != "mobility"]

        # Give the first choice priority in the focused plan. For the others,
        # try one visit at a time so smaller budgets can still cover several items.
        if strategy == "focused" and 0 in activities:
            unit = item_price(items[0]) or 0
            counts[0] = min(desired[0], cap // unit) if unit else desired[0]
            used = unit * counts[0]
        for slot in range(1, max(desired, default=0) + 1):
            for i in activities:
                unit = item_price(items[i]) or 0
                if counts[i] < slot <= desired[i] and used + unit <= cap:
                    counts[i] += 1
                    used += unit

        visits = sum(counts[i] for i in activities if kinds[i] in {"regular", "experience"})
        for i, kind in enumerate(kinds):
            if kind == "mobility":
                unit = item_price(items[i]) or 0
                count = min(visits, desired[i])
                counts[i] = min(count, (cap - used) // unit) if unit else count
                visits -= counts[i]
                used += counts[i] * unit
        apply_counts(items, months, counts)
        plan = {
            "name": name, "strategy": strategy, "description": desc, "items": items,
            "tags": list(dict.fromkeys(c.get("category") or "활동" for c in selected))[:3],
            "expected_changes": [plain_text(c["expected_gain"]) for c, item in zip(selected, items)
                                 if item["count"] and c.get("expected_gain")][:2],
        }
        update_totals(plan, target)
        return plan

    return [
        make_plan("골고루 균형 있게", "balanced", "고른 활동을 부담 없는 횟수로 나눴어요.", target),
        make_plan(f"{plain_text(selected[0]['title'])} 중심", "focused", "첫 번째 활동을 조금 더 자주 해 보도록 담았어요.", target),
        make_plan("가볍게 시작하기", "light", "적은 횟수로 시작하고, 예산은 넉넉히 남겨요.", target * 60 // 100),
    ]


def plan_composer_node(state: PlanableAgentState) -> dict[str, Any]:
    candidates = state.get("candidates") or []
    selected_ids = state.get("selected_candidate_ids") or []
    by_id = {c["id"]: c for c in candidates}
    selected = [by_id[cid] for cid in dict.fromkeys(selected_ids) if cid in by_id] if selected_ids else candidates[:3]
    budget = state.get("budget") or {}
    plans = _deterministic_compose(selected, get_target_budget(budget), plan_months(budget))

    source = "local_rules"
    if plans and has_valid_openrouter_key() and not state.get("budget_retry_count"):
        try:
            # AI may give a qualitative tip. It never receives or returns prices, counts or eligibility.
            titles = [[i["title"] for i in p["items"] if i["count"]] for p in plans]
            out = get_openrouter_llm(streaming=False, max_output_tokens=512).with_structured_output(PlanNotesOutput).invoke([
                SystemMessage(content=PLAN_COMPOSER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(titles, ensure_ascii=False)),
            ])
            for plan, given, tip in zip(plans, titles, out.notes if out else []):
                note = " ".join(plain_text(tip).split())
                if given and 0 < len(note) <= 120 and not _QUANTITATIVE_NOTE.search(note):
                    plan["expected_changes"] = [*plan["expected_changes"][:1], note]
                    source = "openrouter"
        except Exception as exc:
            logger.warning("OpenRouter plan notes unavailable (%s)", type(exc).__name__)
    return {
        "active_agent": "plan_composer",
        "next_agent": "budget_guard",
        "plans": plans, "active_plan_index": 0,
        "assistant_reply": "활동에 맞는 횟수로 세 가지 조합을 만들었어요. 남는 돈은 그대로 두었어요.",
        "response_source": source,
        "agent_trace": [
            make_trace(
                agent="plan_composer",
                decision=f"선택 후보 {len(selected)}건으로 조합 {len(plans)}종 구성 완료 -> 예산 검증 전달",
                handoff_to="budget_guard",
                details={"selected_count": len(selected), "plan_count": len(plans), "response_source": source},
            )
        ],
    }


def budget_guard_node(state: PlanableAgentState) -> dict[str, Any]:
    budget = state.get("budget") or {}
    target, months = get_target_budget(budget), plan_months(budget)
    plans = copy.deepcopy(state.get("plans") or [])
    stage = state.get("stage", "compose_plans")
    retry = int(state.get("budget_retry_count") or 0)
    warnings = [w for w in (state.get("warnings") or []) if w.get("code") != "BUDGET_EXCEEDED"]
    max_overflow = 0
    for idx, plan in enumerate(plans):
        apply_counts(plan.get("items") or [], months)
        update_totals(plan, target)
        if stage == "compose_plans" or idx == int(state.get("active_plan_index") or 0):
            max_overflow = max(max_overflow, plan["total_cost"] - target)
    if max_overflow:
        warnings.append({
            "code": "BUDGET_EXCEEDED", "level": "error", "title": "예산을 넘었어요",
            "message": f"희망 예산을 {max_overflow:,}원 넘었어요. 횟수를 줄여 주세요.",
        })
    next_retry = retry + int(bool(max_overflow))
    will_recompose = stage == "compose_plans" and max_overflow > 0 and next_retry < 2
    handoff = "plan_composer" if will_recompose else "END"
    return {
        "active_agent": "budget_guard",
        "next_agent": handoff,
        "plans": plans, "budget_valid": max_overflow == 0, "budget_overflow_amount": max_overflow,
        "budget_retry_count": next_retry, "warnings": warnings,
        "agent_trace": [
            make_trace(
                agent="budget_guard",
                decision=(
                    f"예산 초과 {max_overflow:,}원 감지 -> plan_composer 재구성 요청"
                    if will_recompose
                    else ("예산·횟수 제약 검증 통과" if max_overflow == 0 else f"예산 초과 {max_overflow:,}원 경고 첨부 후 종료")
                ),
                handoff_to=handoff,
                ontology_applied=["BudgetConstraint", "CountCapRules"],
                details={"target_budget": target, "max_overflow": max_overflow, "retry_count": next_retry},
            )
        ],
    }
