"""Real regional program lookup from data/local_programs.jsonl (strictly grounded, no fabrication)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agent.config import resolve_project_path

_PROGRAMS: list[dict[str, Any]] | None = None

_ACTIVITY_RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "act_badminton": (("체육시설",), ("배드민턴", "배드민턴장")),
    "act_move": (("진료복지",), ("장애인버스", "버스", "셔틀", "이동")),
    "act_sport": (("체육시설", "진료복지"), ("배드민턴", "수영", "체육", "건강", "운동", "산림여가")),
    "act_culture": (("문화체험",), ("전시", "관람", "공원탐방", "문화행사", "산림여가", "문화", "체험")),
    "act_art": (("문화체험", "교육강좌"), ("공예", "만들기", "전시", "미술", "사진", "음악", "창작", "취미")),
    "act_cook": (("교육강좌", "문화체험"), ("요리", "케이크", "베이킹", "쿠킹", "음식")),
    "act_cert": (("교육강좌",), ("교육", "특강", "아카데미", "세미나", "자격", "청년")),
    "act_pc": (("교육강좌",), ("스마트", "디지털", "컴퓨터", "과학", "교육", "LAB")),
    "act_practice": (("교육강좌",), ("청년", "직무", "실습", "취업", "교육")),
    "act_interview": (("교육강좌",), ("청년", "취업", "면접", "교육")),
    "act_live": (("교육강좌", "문화체험"), ("도시농업", "클리닉", "생활", "정원", "교육", "청년")),
    "act_friend": (("문화체험", "교육강좌"), ("원데이", "체험", "클리닉", "탐방", "문화행사", "소모임")),
    "act_coffee": (("문화체험", "교육강좌"), ("원데이", "티톡", "카페", "커피", "체험", "취미")),
}


def get_local_programs() -> list[dict[str, Any]]:
    global _PROGRAMS
    if _PROGRAMS is not None:
        return _PROGRAMS
    path: Path = resolve_project_path("LOCAL_PROGRAMS_PATH", "./data/local_programs.jsonl")
    if not path.exists():
        _PROGRAMS = []
        return _PROGRAMS
    loaded: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                loaded.append(json.loads(line))
    _PROGRAMS = loaded
    return _PROGRAMS


def _public_program(prog: dict[str, Any]) -> dict[str, str]:
    """Expose only the minimal user-facing columns needed to inspect and apply."""
    return {
        "title": prog["title"],
        "org": prog["org"],
        "place": prog["place"],
        "schedule": prog["schedule"],
        "fee": prog["fee"],
        "status": prog["status"],
        "apply_url": prog["apply_url"],
    }


def match_local_programs(
    sido: str,
    sigungu: str,
    item: dict[str, Any],
    limit: int = 3,
) -> list[dict[str, str]]:
    """Return real, applicable regional programs for an activity item. Never fabricates."""
    if item.get("source_type") != "activity":
        return []
    sido_clean = (sido or "").strip()
    sigungu_clean = (sigungu or "").strip()
    if not sido_clean:
        return []

    regional = [p for p in get_local_programs() if p.get("sido") == sido_clean]
    if not regional:
        return []

    cid = str(item.get("candidate_id") or item.get("id") or "")
    title = str(item.get("title") or "")
    cats, terms = _ACTIVITY_RULES.get(cid, ((), ()))
    if not cats and not terms:
        # Custom user-added activity: match strictly by meaningful keywords in its title.
        tokens = [t for t in re.findall(r"[A-Za-z0-9가-힣]{2,}", title) if t not in {"수업", "활동", "체험", "준비", "지원"}]
        if not tokens:
            return []
        terms = tuple(tokens)

    scored: list[tuple[int, dict[str, Any]]] = []
    for prog in regional:
        hay = f"{prog.get('title', '')} {prog.get('category', '')} {prog.get('subcategory', '')}"
        relevance = 0
        if cats and prog.get("category") in cats:
            relevance += 2
        term_hits = sum(1 for t in terms if t in hay)
        relevance += term_hits * 3
        # For strict activities (badminton, transit, cooking, custom), require direct term match.
        if cid in {"act_badminton", "act_move", "act_cook"} or not cats:
            if term_hits == 0:
                continue
        if relevance <= 0:
            continue

        locality = 10 if (sigungu_clean and prog.get("sigungu") == sigungu_clean) else 0
        status_bonus = 2 if prog.get("status") == "접수중" else 0
        scored.append((locality + relevance + status_bonus, prog))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_public_program(p) for _, p in scored[:limit]]
