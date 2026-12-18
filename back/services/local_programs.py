"""Real regional program lookup from data/local_programs.jsonl (strict topical matching, no fabrication)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agent.config import resolve_project_path

_PROGRAMS: list[dict[str, Any]] | None = None

_KIDS_ONLY = re.compile(r"어린이|초등|유아|영유아|미취학|키즈|주니어|겨울방학")
_ADULT_OK = re.compile(r"성인|전연령|일반|제한없음|청년|장애인")

# Strict topical keywords required for each activity (never match on broad category alone)
_ACTIVITY_TOPICS: dict[str, tuple[str, ...]] = {
    "act_badminton": ("배드민턴",),
    "act_move": ("장애인버스", "휠체어"),
    "act_sport": ("배드민턴", "수영", "체육", "건강검진", "운동", "암벽", "농구", "탁구", "요가", "필라테스"),
    "act_culture": ("문화관광", "문화행사", "전시해설", "박물관", "미술관", "공연", "산림여가", "공원탐방", "정원"),
    "act_art": ("공예", "수채", "미술", "그림", "도예", "목공", "사진", "음악", "악기", "자개", "창작"),
    "act_cook": ("요리", "케이크", "베이킹", "쿠킹", "제과", "제빵", "다과"),
    "act_cert": ("자격증", "자격", "기능사", "기사", "바리스타"),
    "act_pc": ("디지털", "컴퓨터", "코딩", "인공지능", "로봇", "스마트폰"),
    "act_practice": ("직무", "실습", "바리스타", "카페"),
    "act_interview": ("취업", "면접", "진로", "취업전략"),
    "act_live": ("자립", "경제", "금융", "돈 관리", "소나무학교"),
    "act_friend": ("동호회", "소모임", "티톡", "소나무학교", "원데이"),
    "act_coffee": ("커피", "바리스타", "카페"),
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


def _dedupe_key(prog: dict[str, Any]) -> tuple[str, str]:
    """Group numbered courts/buses (e.g. 솔라티14호/솔라티13호 or 코트1/코트2) so users see diverse venues."""
    title = prog.get("title") or ""
    if "장애인버스" in title:
        kind = "시티투어" if "시티투어" in title else ("소형" if "소형" in title else "대형")
        return ("장애인버스", kind)
    org = re.sub(r"\d+\s*호(?:차)?|\d+\s*번\s*코트|\d+", "", prog.get("org") or "").strip()
    return (prog.get("sigungu") or "", org or title)


def match_local_programs(
    sido: str,
    sigungu: str,
    item: dict[str, Any],
    limit: int = 3,
    age: int | None = None,
) -> list[dict[str, str]]:
    """Return real, topically relevant regional programs for an activity item. Never fabricates."""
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
    terms = _ACTIVITY_TOPICS.get(cid)
    if terms is None:
        # Custom user-added activity: require direct match on meaningful title keywords.
        tokens = [
            t
            for t in re.findall(r"[A-Za-z0-9가-힣]{2,}", title)
            if t not in {"수업", "활동", "체험", "준비", "지원", "교육", "연습", "모임", "프로그램"}
        ]
        if not tokens:
            return []
        terms = tuple(tokens)

    is_adult = age is None or age >= 18
    scored: list[tuple[int, dict[str, Any]]] = []
    for prog in regional:
        p_title = prog.get("title", "")
        p_sub = prog.get("subcategory", "")
        p_org = prog.get("org", "")
        if is_adult and _KIDS_ONLY.search(f"{p_title} {p_org}") and not _ADULT_OK.search(p_title):
            continue
        hay = f"{p_title} {p_sub}"
        term_hits = sum(1 for t in terms if t in hay)
        if term_hits == 0:
            continue

        locality = 10 if (sigungu_clean and prog.get("sigungu") == sigungu_clean) else 0
        status_bonus = 2 if prog.get("status") == "접수중" else 0
        scored.append((locality + term_hits * 4 + status_bonus, prog))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    results: list[dict[str, str]] = []
    seen_venues: set[tuple[str, str]] = set()
    for _, prog in scored:
        key = _dedupe_key(prog)
        if key in seen_venues:
            continue
        seen_venues.add(key)
        results.append(_public_program(prog))
        if len(results) >= limit:
            break
    return results
