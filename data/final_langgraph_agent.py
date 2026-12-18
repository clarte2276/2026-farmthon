#!/usr/bin/env python3
"""
final_langgraph_agent.py
Starter LangGraph Neuro-Symbolic Welfare Agent using:
  1) `final_ontology.ttl` (OWL 2 DL structured reasoning & verification)
  2) `final_policy_chunks.jsonl` (1,628 policy chunks RAG)

Graph Flow:
  extract_profile -> (missing info? -> ask_clarification)
                  -> query_ontology -> retrieve_policy_rag -> synthesize_answer

Usage:
  - Demo test (no API key / no pip install needed):
      python3 final_langgraph_agent.py --demo "제주시 거주 지체장애 기초수급자인데 지원받을 수 있는 보조기기랑 개인예산제 알려줘"
  - Full LangGraph + Gemini LLM run (after `pip install -r final_requirements.txt` and setting GOOGLE_API_KEY):
      python3 final_langgraph_agent.py "김해시 시각장애 차상위인데 건보 보조기기 사각지대인지 알려줘"
"""

from __future__ import annotations

import argparse
import os
import re
from typing import Any, Dict, List, Optional, TypedDict

from final_ontology_tools import (
    DISABILITY_ALIASES,
    check_coverage_gap,
    get_nhis_benefit_rules,
    get_store,
    lookup_region_profile,
    normalize_disability_code,
    search_assistive_devices,
    search_policy_chunks,
    search_welfare_services,
)


class WelfareAgentState(TypedDict, total=False):
    user_query: str
    region_name: str
    disability_code: str
    income_bracket: str
    needs_clarification: bool
    clarification_question: str
    ontology_context: Dict[str, Any]
    policy_chunks: List[Dict[str, Any]]
    final_answer: str


# =========================================================================
# Node 1: Extract User Profile (Region, Disability, Income)
# =========================================================================
def extract_profile_node(state: WelfareAgentState) -> WelfareAgentState:
    q = state.get("user_query", "")
    store = get_store()

    # 1) Disability detection
    dcode = ""
    for alias, code in DISABILITY_ALIASES.items():
        if alias in q:
            dcode = code
            break
    if not dcode:
        m = re.search(r"\b(D\d{2})\b", q.upper())
        if m:
            dcode = m.group(1)

    # 2) Region detection against actual 269 sigungu names
    region_hit = ""
    for r in store.regions.values():
        short_sgg = r["korean_name"].split()[-1]
        if len(short_sgg) >= 2 and short_sgg in q:
            region_hit = short_sgg
            break

    # 3) Income detection
    income = "low_income" if any(k in q for k in ("기초", "수급", "차상위", "저소득")) else "general"

    needs_clar = (not dcode and not region_hit)
    clar_q = (
        "정확한 맞춤 조회를 위해 **거주 시군구**(예: 제주시, 관악구) 또는 **장애유형**(예: 지체장애, 시각장애)을 알려주세요."
        if needs_clar else ""
    )
    return {
        "region_name": region_hit,
        "disability_code": dcode,
        "income_bracket": income,
        "needs_clarification": needs_clar,
        "clarification_question": clar_q,
    }


def route_after_extract(state: WelfareAgentState) -> str:
    return "ask_clarification" if state.get("needs_clarification") else "query_ontology"


# =========================================================================
# Node 2A: Ask Clarification
# =========================================================================
def ask_clarification_node(state: WelfareAgentState) -> WelfareAgentState:
    return {"final_answer": state.get("clarification_question", "추가 정보를 입력해 주세요.")}


# =========================================================================
# Node 2B: Query Final OWL 2 Ontology
# =========================================================================
def query_ontology_node(state: WelfareAgentState) -> WelfareAgentState:
    ctx: Dict[str, Any] = {}
    if state.get("region_name"):
        ctx["region_profile"] = lookup_region_profile(state["region_name"])
    if state.get("disability_code"):
        dcode = state["disability_code"]
        ctx["coverage_gap"] = check_coverage_gap(dcode)
        ctx["assistive_devices"] = search_assistive_devices(
            dcode, income_bracket=state.get("income_bracket", "general"), limit=8
        )
        ctx["welfare_services"] = search_welfare_services(dcode, limit=8)
        ctx["nhis_rules"] = get_nhis_benefit_rules(dcode)
    return {"ontology_context": ctx}


# =========================================================================
# Node 3: Retrieve Policy 원문 Chunks (RAG)
# =========================================================================
def retrieve_policy_rag_node(state: WelfareAgentState) -> WelfareAgentState:
    res = search_policy_chunks(
        query=state.get("user_query", ""),
        disability_query=state.get("disability_code", ""),
        top_k=4,
    )
    return {"policy_chunks": res.get("chunks", [])}


# =========================================================================
# Node 4: Synthesize Grounded Answer (LLM if available, else deterministic template)
# =========================================================================
def synthesize_answer_node(state: WelfareAgentState) -> WelfareAgentState:
    ctx = state.get("ontology_context", {})
    chunks = state.get("policy_chunks", [])

    # Optional Gemini LLM synthesis when GOOGLE_API_KEY + langchain_google_genai are installed
    if os.environ.get("GOOGLE_API_KEY"):
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0.1)
            prompt = (
                "당신은 파밍톤 장애인 복지·접근성 전문 AI 상담사입니다.\n"
                "반드시 아래 [온톨로지 검증 결과]와 [정책 원문 근거]의 수치와 사실만 사용하여 한국어로 명확하고 친절하게 답변하세요.\n\n"
                f"[사용자 질문]\n{state.get('user_query')}\n\n"
                f"[온톨로지 검증 결과]\n{ctx}\n\n"
                f"[정책 원문 근거]\n{chunks}\n"
            )
            resp = llm.invoke(prompt)
            return {"final_answer": resp.content}
        except Exception:
            pass

    # Deterministic structured summary (works offline without API key)
    lines = ["[파밍톤 온톨로지 + 정책 RAG 분석 결과]"]
    rp = ctx.get("region_profile")
    if rp and rp.get("found"):
        reg = rp["region"]
        lines.append(
            f"- 거주지: {reg['korean_name']} | 등급 {reg['infra_gap_grade']} | 거주적합도 {reg['composite_livability_index']}점 | "
            f"2026 개인예산제 시범: {'대상(R1)' if reg['is_personal_budget_pilot_2026'] else '비대상'} | "
            f"무장애 POI 클러스터 {len(rp['accessibility_poi_clusters'])}종 연결"
        )
    cg = ctx.get("coverage_gap")
    if cg and cg.get("found"):
        dis = cg["disability"]
        gap_txt = "건보 급여 사각지대(R7 경보: 고용공단·복지부 채널 우선 활용 필요)" if dis["is_nhis_coverage_gap"] else "건보 급여 매핑됨"
        lines.append(
            f"- 장애유형: {dis['korean_name']} ({dis['disability_code']}) | {gap_txt} "
            f"(건보 {dis['nhis_device_count']} / 고용 {dis['kead_device_count']} / 복지부 {dis['mohw_grant_device_count']})"
        )
    dev = ctx.get("assistive_devices")
    if dev:
        sf = dev["summary_flags"]
        lines.append(
            f"- 맞춤 보조기기: 총 {dev['total_matched']}건 "
            f"(검수필수 R4 {sf['inspection_required_count_R4']}건 · 저소득 0원 R5 {sf['low_income_zero_copay_count_R5']}건 · 고가 사전승인 R6 {sf['high_cost_nhis_preapproval_count_R6']}건)"
        )
        for item in dev["top_devices"][:3]:
            lines.append(f"  · {item['korean_name']} ({item['source_program']}, {item['price_krw'] or 0:,}원)")
    svc = ctx.get("welfare_services")
    if svc:
        lines.append(f"- 연계 복지서비스: 총 {svc['total_matched']}건")
        for s in svc["top_services"][:3]:
            lines.append(f"  · {s['korean_name']} ({s['domain']})")
    if chunks:
        lines.append(f"- 정책 원문 근거 ({len(chunks)}건 검색됨):")
        for c in chunks[:2]:
            lines.append(f"  · [{c['program_name']} p.{c['page_num']}] {c['section_title']}")

    return {"final_answer": "\n".join(lines)}


def build_langgraph_app():
    """Compiles the official LangGraph StateGraph."""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(WelfareAgentState)
    graph.add_node("extract_profile", extract_profile_node)
    graph.add_node("ask_clarification", ask_clarification_node)
    graph.add_node("query_ontology", query_ontology_node)
    graph.add_node("retrieve_policy_rag", retrieve_policy_rag_node)
    graph.add_node("synthesize_answer", synthesize_answer_node)

    graph.add_edge(START, "extract_profile")
    graph.add_conditional_edges(
        "extract_profile",
        route_after_extract,
        {
            "ask_clarification": "ask_clarification",
            "query_ontology": "query_ontology",
        },
    )
    graph.add_edge("ask_clarification", END)
    graph.add_edge("query_ontology", "retrieve_policy_rag")
    graph.add_edge("retrieve_policy_rag", "synthesize_answer")
    graph.add_edge("synthesize_answer", END)
    return graph.compile()


def run_demo_without_langgraph(query: str) -> str:
    """Runs the exact same 4-node graph flow locally without requiring pip packages."""
    state: WelfareAgentState = {"user_query": query}
    state.update(extract_profile_node(state))
    if route_after_extract(state) == "ask_clarification":
        state.update(ask_clarification_node(state))
        return state["final_answer"]
    state.update(query_ontology_node(state))
    state.update(retrieve_policy_rag_node(state))
    state.update(synthesize_answer_node(state))
    return state["final_answer"]


def main():
    parser = argparse.ArgumentParser(description="Farmington Final Ontology LangGraph Agent")
    parser.add_argument("query", nargs="?", default="제주시 거주 지체장애 기초수급자인데 보조기기랑 개인예산제 알려줘")
    parser.add_argument("--demo", action="store_true", help="Run local fallback demo without requiring LangGraph installed")
    args = parser.parse_args()

    if args.demo:
        print(run_demo_without_langgraph(args.query))
        return

    try:
        app = build_langgraph_app()
        out = app.invoke({"user_query": args.query})
        print(out.get("final_answer", ""))
    except ImportError:
        print("[Notice] langgraph 패키지가 미설치되어 로컬 데모 모드로 실행합니다. (pip install -r final_requirements.txt)\n")
        print(run_demo_without_langgraph(args.query))


if __name__ == "__main__":
    main()
