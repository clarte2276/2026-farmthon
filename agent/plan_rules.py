"""Single source of truth for prices, realistic quantities and plan totals."""

from __future__ import annotations

from typing import Any

from agent.presentation import plain_badges, plain_text

DEFAULT_MONTHS = 6
MAX_PLAN_MONTHS = 6
FIXED_CONVERSION_RATIO = 20
EXPERIENCE_LIMIT = 2  # across the whole plan, not per month

# Four weeks per month: the two weekly classes are the most intensive options.
_MONTHLY_LIMITS = {
    "act_cert": 4, "act_coffee": 2, "act_practice": 8, "act_interview": 4,
    "act_pc": 4, "act_sport": 8, "act_cook": 2, "act_art": 4,
    "act_friend": 4, "act_live": 4,
}


def plan_months(budget: dict[str, Any]) -> int:
    return min(MAX_PLAN_MONTHS, max(1, int(budget.get("months") or DEFAULT_MONTHS)))


def item_price(item: dict[str, Any]) -> int | None:
    price = item.get("unit_price")
    if not isinstance(price, int) or isinstance(price, bool) or price < 0:
        return None
    # Only verified public supports and assistive devices can have a zero charge.
    if price == 0 and item.get("source_type") == "activity":
        return None
    return price


def count_kind(item: dict[str, Any]) -> str:
    if item.get("source_type") in {"assistive_device", "welfare_service"} or item.get("unit_label") in {"대", "연계"}:
        return "single"
    cid = item.get("candidate_id", item.get("id"))
    label = item.get("unit_label") or ""
    title = "".join((item.get("title") or "").split())
    if (cid == "act_move" or label in {"외출", "이동"}
            or any(text in title for text in ("이동지원", "이동도움", "이동서비스", "차량지원", "콜택시", "교통지원"))):
        return "mobility"
    if (cid in {"act_culture", "act_badminton"} or label == "체험"
            or any(text in title for text in ("체험", "원데이", "일일수업", "하루수업"))):
        return "experience"
    return "regular"


def monthly_limit(item: dict[str, Any]) -> int:
    cid = item.get("candidate_id", item.get("id"))
    return _MONTHLY_LIMITS.get(cid, 8 if item.get("unit_label") == "수업" else 4)


def max_counts(items: list[dict[str, Any]], months: int) -> list[int]:
    kinds = [count_kind(item) for item in items]
    limits = [
        1 if kind == "single" else EXPERIENCE_LIMIT if kind == "experience" else
        months * monthly_limit(item) if kind == "regular" else 0
        for item, kind in zip(items, kinds)
    ]
    trips = sum(limit for limit, kind in zip(limits, kinds) if kind == "regular")
    trips += min(EXPERIENCE_LIMIT, sum(limit for limit, kind in zip(limits, kinds) if kind == "experience"))
    return [trips if kind == "mobility" else limit for limit, kind in zip(limits, kinds)]


def limit_counts(items: list[dict[str, Any]], months: int, requested: list[int] | None = None) -> list[int]:
    """Cap each item, the combined trial visits, and transport linked to actual activities."""
    kinds = [count_kind(item) for item in items]
    counts = [min(cap, max(0, int((requested[i] if requested is not None else item.get("count")) or 0)))
              for i, (item, cap) in enumerate(zip(items, max_counts(items, months)))]
    experiences = EXPERIENCE_LIMIT
    for i, kind in enumerate(kinds):
        if kind == "experience":
            counts[i] = min(experiences, counts[i])
            experiences -= counts[i]
    remaining_trips = sum(count for count, kind in zip(counts, kinds) if kind in {"experience", "regular"})
    for i, kind in enumerate(kinds):
        if kind == "mobility":
            counts[i] = min(remaining_trips, counts[i])
            remaining_trips -= counts[i]
    return counts


def apply_counts(items: list[dict[str, Any]], months: int, requested: list[int] | None = None) -> list[int]:
    counts = limit_counts(items, months, requested)
    for item, count, cap in zip(items, counts, max_counts(items, months)):
        item.update(count=count, max_count=cap, count_kind=count_kind(item), unit_price=item_price(item))
    return counts


def total_cost(items: list[dict[str, Any]]) -> int:
    # Unpriced activities are pending confirmation, not free. They do not enter the sum.
    return sum((item_price(item) or 0) * max(0, int(item.get("count") or 0)) for item in items)


def update_totals(plan: dict[str, Any], target: int) -> None:
    cost = total_cost(plan.get("items") or [])
    plan.update(total_cost=cost, remaining_budget=target - cost, usage_pct=round(cost / target * 100, 1) if target else 0.0)


def plan_item(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": candidate["id"],
        "title": plain_text(candidate["title"]),
        "source_type": candidate["source_type"],
        "unit_label": plain_text(candidate.get("unit_label")) or "회",
        "unit_price": item_price(candidate),
        "count": 0,
        "ontology_badges": plain_badges(candidate.get("ontology_badges") or []),
    }
