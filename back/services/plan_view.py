"""View models for new and previously saved drafts (no access-control changes)."""

from __future__ import annotations

from typing import Any

from agent.plan_rules import count_kind, item_price, max_counts, plan_months
from agent.presentation import citation_for_display, plain_badges, plain_text
from back.services.local_programs import match_local_programs


def item_view(item: dict[str, Any], sido: str = "", sigungu: str = "", age: int | None = None) -> dict[str, Any]:
    out = {**item, "unit_price": item_price(item), "ontology_badges": plain_badges(item.get("ontology_badges") or [])}
    for field in ("title", "unit_label", "category", "description", "schedule_hint", "expected_gain"):
        if field in out:
            out[field] = plain_text(out[field]).replace("건보", "건강보험")
    if out.get("policy_citation"):
        out["policy_citation"] = citation_for_display(out["policy_citation"])
    if sido:
        out["local_programs"] = match_local_programs(sido, sigungu, out, age=age)
    return out


def usable_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in candidates if not (c.get("source_type") == "activity" and c.get("unit_price") == 0)]


def plan_view(
    plan: dict[str, Any],
    budget: dict[str, Any],
    sido: str = "",
    sigungu: str = "",
    age: int | None = None,
) -> dict[str, Any]:
    items = [item_view(i, sido=sido, sigungu=sigungu, age=age) for i in plan.get("items") or []]
    for item, cap in zip(items, max_counts(items, plan_months(budget))):
        item.update(max_count=cap, count_kind=count_kind(item))
    return {
        **plan, "items": items,
        "name": plain_text(plan.get("name")) or "선택 조합",
        "description": plain_text(plan.get("description")),
        "tags": [plain_text(t) for t in plan.get("tags", []) if plain_text(t)],
        "expected_changes": [plain_text(t) for t in plan.get("expected_changes", []) if plain_text(t)],
    }