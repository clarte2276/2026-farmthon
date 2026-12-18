"""Plain-language projections of policy data, including older saved plans."""

from __future__ import annotations

import re
from html import unescape
from typing import Any

INSPECTION = "받은 뒤 확인(검수)이 필요해요"
PREAPPROVAL = "비싼 기기라 미리 승인이 필요해요"
NO_COVERAGE = "이 장애유형은 건강보험 보조기기 지원이 없어요"
ZERO_COPAY = "본인부담 0원으로 지원받을 수 있어요"

_RULE_LABELS = {
    "R1": "개인예산제 시범지역이에요",
    "R2": "이용할 수 있는 편의시설이 많아요",
    "R3": "이동 도움을 먼저 살펴봐요",
    "R4": INSPECTION,
    "R5": ZERO_COPAY,
    "R6": PREAPPROVAL,
    "R7": NO_COVERAGE,
    "R8": "시범사업 상담을 받을 수 있어요",
}
_PROGRAM_LABELS = {"NHIS_Insured": "국민건강보험 지원", "KEAD_Work": "한국장애인고용공단 지원", "MOHW_Grant": "보건복지부 보조기기 지원"}
_INTERNAL = r"(?<![a-zA-Z0-9])(?:R[1-8](?:\s*[~·–-]\s*R?[1-8])*|HermiT|OWL(?:\s*2)?|budget_guard|OpenRouter|RAG)(?![a-zA-Z0-9])"
_INTERNAL_PARENS = re.compile(rf"\([^()]*{_INTERNAL}[^()]*\)", re.IGNORECASE)
_INTERNAL_TAGS = re.compile(rf"\[[^\[\]]*{_INTERNAL}[^\[\]]*\]", re.IGNORECASE)


def plain_text(value: Any) -> str:
    """Render data as text, not Markdown/HTML. Keep useful breaks for lists."""
    text = unescape(str(value or ""))
    text = re.sub(r"<br\s*/?\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)
    text = re.sub(r"\[([^\]\n]+)\]\([^)\n]+\)", r"\1", text)
    text = re.sub(r"(?<!\S)#{1,6}\s+", "", text)
    text = re.sub(r"\*{1,3}([^*\n]+)\*{1,3}|_{2}([^_\n]+)_{2}", lambda m: m[1] or m[2], text)
    text = text.replace("**", "").replace("`", "")
    text = _INTERNAL_PARENS.sub("", text)
    text = _INTERNAL_TAGS.sub("", text)
    text = re.sub(_INTERNAL, "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?:온톨로지\s*(?:기반)?\s*)", "", text)
    for key, name in _PROGRAM_LABELS.items():
        text = text.replace(key, name)
    text = re.sub(r"\b[^\s/|]+\.(?:md|pdf|ttl|jsonl)\b", "", text, flags=re.IGNORECASE)
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def _policy_segments(value: Any) -> list[str]:
    """Flatten both normal Markdown tables and collapsed inline table rows."""
    raw = str(value or "")
    if "|" not in raw:
        segments = plain_text(raw).splitlines()
    else:
        # Data ingestion sometimes flattens rows to `| cell | cell | | next |`.
        rows = re.split(r"\|\s*\|\s*(?=[^\s|])|\n(?=\s*\|)", raw)
        segments = []
        for index, row in enumerate(rows):
            cells = [" / ".join(plain_text(cell).splitlines()) for cell in row.strip().strip("|").split("|")]
            cells = [cell for cell in cells if cell and not re.fullmatch(r":?-{2,}:?", cell)]
            if not cells:
                continue
            if index == 0 and len(cells) > 1 and cells[-2:] == ["구분", "내용"]:
                cells = cells[:-2]
            segments.append(": ".join(cells[:2]) + (" · " + " · ".join(cells[2:]) if len(cells) > 2 else ""))
    return [line.strip(" -•·") for line in segments if line.strip(" -•·")]


def policy_detail(value: Any) -> str:
    return "\n".join(_policy_segments(value))


def _first_notes(value: Any, limit: int = 150) -> str:
    text = " ".join(_policy_segments(value))
    sentences = re.split(r"(?<=[.!?。])\s+", text)
    note = " ".join(sentences[:2]).strip()
    if len(note) > limit:
        prefix = note[:limit + 1].rsplit(" ", 1)
        note = (prefix[0] if len(prefix) == 2 else note[:limit]) + "…"
    return note


def citation_for_display(citation: dict[str, Any]) -> dict[str, Any]:
    # Leave the file path and raw markup out of user-facing responses.
    name = " ".join(plain_text(citation.get("program_name")).split()) or "사업 안내"
    page = str(citation.get("page_num") or "").strip()
    excerpt = citation.get("summary") or citation.get("excerpt") or citation.get("content")
    summary = _first_notes(str(excerpt or "").split("|", 1)[0], 78)
    heading = _first_notes(citation.get("section_title"), 82)
    if not summary or summary in {name, heading}:
        summary = f"{heading}에 관한 안내예요." if heading and heading != name else "이 사업의 지원 내용과 이용 방법을 확인해 보세요."
    return {
        "chunk_id": citation.get("chunk_id"),
        "program_name": name,
        "page_num": page if re.fullmatch(r"\d+(?:\s*[-–~]\s*\d+)?", page) else None,
        "summary": summary,
    }


def plain_badges(badges: list[str]) -> list[str]:
    labels = []
    for badge in badges:
        match = re.match(r"^\s*(R[1-8])\b", badge)
        label = _RULE_LABELS[match[1]] if match else plain_text(badge)
        if label and label not in labels:
            labels.append(label)
    return labels


def checklist_for_display(checklist: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for item in checklist:
        title = str(item.get("title") or "")
        # Previously saved device titles begin with a rule tag; retain the device name.
        tag = re.match(r"^\[(R[1-8])[^\]]*\]\s*", title)
        if tag:
            title = f"{_RULE_LABELS[tag[1]]} · {title[tag.end():]}"
        title = plain_text(title).replace("건보 지급규칙", "건강보험 이용 안내")
        detail = policy_detail(item.get("detail"))
        output.append({**item, "title": title or "확인할 일", "detail": detail})
    return output
