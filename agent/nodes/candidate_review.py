"""Review recommendation coverage and retrieve policy evidence requested by the review."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agent.config import get_openrouter_llm, has_valid_openrouter_key
from agent.nodes.supervisor import make_trace
from agent.ontology_store import get_ontology_store
from agent.presentation import citation_for_display
from agent.prompts import CANDIDATE_REVIEWER_SYSTEM_PROMPT
from agent.state import CandidateReviewOutput, PlanableAgentState
from agent.tools import search_policy_chunks

logger = logging.getLogger(__name__)

_DEVICE_PROGRAMS = {"NHIS_Insured": "건강보험", "MOHW_Grant": "교부사업", "KEAD_Work": "고용공단"}
DEVICE_TERMS = ("휠체어", "보청기", "점자", "전동침대", "의사소통기기")
_TRANSPORT_NEED = re.compile(
    r"이동\s*(?:지원|도움|이\s*어려)|교통\s*(?:지원|도움)|콜택시|데려다|(?:가기|가기가|오가기|오가기가)\s*(?:힘들|어려)"
)
_DECLINED = re.compile(r"^(?:은|는|이|가|을|를|도)?\s*(?:말고|빼|필요\s*없|안\s*(?:할|하고\s*싶)|원치\s*않)")


def _requested(messages: list[str], pattern: re.Pattern[str]) -> bool:
    for message in reversed(messages):
        if match := pattern.search(message):
            return not _DECLINED.match(message[match.end():])
    return False


def user_vision_messages(state: PlanableAgentState) -> list[str]:
    return [
        str(msg.content if isinstance(msg, HumanMessage) else msg.get("content", "")).strip()
        for msg in (state.get("messages") or [])
        if isinstance(msg, HumanMessage) or (isinstance(msg, dict) and msg.get("role") == "user")
    ]


def _compact(text: str) -> str:
    return "".join(text.split()).casefold()


def candidate_policy_query(candidate: dict[str, Any]) -> str:
    if device_id := candidate.get("device_id"):
        device = get_ontology_store().devices_by_id.get(device_id, {})
        return " ".join(filter(None, [
            _DEVICE_PROGRAMS.get(device.get("source_program", "")), candidate["category"], candidate["title"],
        ]))
    return candidate["title"]


def find_candidate_citation(
    candidate: dict[str, Any], chunks: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Tie device evidence to its program and service evidence to its identity."""
    device_id = candidate.get("device_id")
    service_id = candidate.get("service_id")
    if device_id:
        device = get_ontology_store().devices_by_id.get(device_id, {})
        program = _DEVICE_PROGRAMS.get(device.get("source_program", ""))
        category = _compact(re.sub(r"\s+[가-힣]군$", "", candidate["category"]))
        terms = {category, _compact(device.get("korean_name", ""))} - {"", "보조기기"}
        candidates = [
            ch for ch in chunks
            if program and program in _compact(ch["program_name"])
            and any(term in _compact(ch["section_title"] + " " + ch["content"]) for term in terms)
        ]
    elif service_id:
        title = _compact(candidate["title"])
        candidates = [
            ch for ch in chunks
            if service_id == ch.get("linked_service_id")
            or (title and title in _compact(ch["program_name"] + " " + ch["section_title"]))
        ]
    else:
        return None
    return citation_for_display(candidates[0]) if candidates else None


def candidate_reviewer_node(state: PlanableAgentState) -> dict[str, Any]:
    """Independently compare the proposal to explicit user needs and its supporting evidence."""
    proposed = state.get("candidates") or []
    proposed_ids = {candidate["id"] for candidate in proposed}
    pool = {candidate["id"]: candidate for candidate in (state.get("candidate_pool") or [])}
    messages = user_vision_messages(state)
    text = " ".join(messages)
    required = [
        cid for requested, cid in (
            (_requested(messages, re.compile("배드민턴")), "act_badminton"),
            (_requested(messages, _TRANSPORT_NEED), "act_move"),
        )
        if requested and cid in pool and cid not in proposed_ids
    ]

    # A named device should be represented if the ontology supplied a matching option.
    device_terms = [term for term in DEVICE_TERMS if _requested(messages, re.compile(term))]
    requested_support = [
        candidate for candidate in pool.values()
        if (candidate["source_type"] == "assistive_device" and (
            any(term in _compact(candidate["title"]) for term in device_terms)
            if device_terms else "보조기기" in text
        )) or (candidate["source_type"] == "welfare_service" and "복지서비스" in _compact(text))
    ]
    for source_type in ("assistive_device", "welfare_service"):
        options = [item["id"] for item in requested_support if item["source_type"] == source_type]
        if options and proposed_ids.isdisjoint(options):
            required.append(options[0])

    source = "local_rules"
    model_required = []
    alternatives = {
        cid: item for cid, item in pool.items()
        if cid not in proposed_ids and cid not in required
        and item["source_type"] == "activity" and item["related_to_vision"]
    }
    if messages and alternatives and not state.get("recommendation_revisions") and has_valid_openrouter_key():
        try:
            payload = {
                "user_messages": messages[-8:],
                "covered_titles": [item["title"] for item in proposed] + [pool[cid]["title"] for cid in required],
                "alternatives": {cid: item["title"] for cid, item in alternatives.items()},
            }
            llm = get_openrouter_llm(temperature=0.0, streaming=False, max_output_tokens=384)
            output = llm.with_structured_output(CandidateReviewOutput).invoke([
                SystemMessage(content=CANDIDATE_REVIEWER_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ])
            if output is not None:
                source = "openrouter"
                for match in output.missing:
                    quote = match.user_quote.strip()
                    if match.candidate_id in alternatives and len(quote) >= 2 and any(
                        quote in message for message in messages[-8:]
                    ):
                        model_required.append(match.candidate_id)
        except Exception as exc:
            logger.warning("OpenRouter recommendation review unavailable (%s)", type(exc).__name__)

    required = list(dict.fromkeys([*required, *model_required]))
    relevant_ids = proposed_ids.union(required)
    missing_evidence = [
        item["id"] for item in requested_support
        if item["id"] in relevant_ids and not item.get("policy_citation")
    ]
    review = {
        "required_ids": required,
        "missing_evidence_ids": missing_evidence,
        "unavailable_device_terms": [
            term for term in device_terms
            if not any(term in _compact(item["title"]) for item in requested_support)
        ],
        "model_required_ids": list(dict.fromkeys(model_required)),
        "source": source,
    }
    return {
        "active_agent": "candidate_reviewer",
        "next_agent": "recommendation_supervisor",
        "recommendation_review": review,
        "agent_trace": [make_trace(
            "candidate_reviewer",
            f"후보 누락 {len(required)}건, 관련 정책 근거 미확인 {len(missing_evidence)}건",
            "recommendation_supervisor",
            details={**review, "candidate_ids": [item["id"] for item in proposed]},
        )],
    }


def candidate_policy_retriever_node(state: PlanableAgentState) -> dict[str, Any]:
    """Search the policy corpus again using the specific candidates flagged by the reviewer."""
    pool = {candidate["id"]: candidate for candidate in (state.get("candidate_pool") or [])}
    requested = (state.get("recommendation_review") or {}).get("missing_evidence_ids", [])
    primary = (state.get("profile") or {}).get("primary_disability") or ""
    evidence = dict(state.get("candidate_citations") or {})
    for cid in requested:
        if cid in pool:
            candidate = pool[cid]
            hits = search_policy_chunks(candidate_policy_query(candidate), primary, top_k=40)
            if citation := find_candidate_citation(candidate, hits["chunks"]):
                evidence[cid] = citation

    citations = {c["chunk_id"]: c for c in (state.get("policy_citations") or [])}
    citations.update({c["chunk_id"]: c for c in evidence.values()})
    return {
        "active_agent": "candidate_policy_retriever",
        "next_agent": "candidate_recommender",
        "candidate_citations": evidence,
        "policy_citations": list(citations.values()),
        "agent_trace": [make_trace(
            "candidate_policy_retriever", "검토에서 지정한 후보의 정책 근거 재조회", "candidate_recommender",
            details={
                "requested_candidate_ids": requested,
                "matched_policy_ids": {cid: evidence[cid]["chunk_id"] for cid in requested if cid in evidence},
            },
        )],
    }
