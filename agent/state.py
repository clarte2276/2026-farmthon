"""LangGraph state TypedDicts and Pydantic structured output schemas."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Literal, TypedDict

from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class UserProfile(TypedDict, total=False):
    writer_role: str
    birth_date: str
    age: int
    sido: str
    sigungu: str
    sigungu_code: str
    welfare_center: str
    primary_disability: str
    secondary_disabilities: List[str]
    severity: Literal["중증", "경증"]
    income_bracket: Literal["basic_livelihood", "near_poverty", "general"]


class BudgetConfig(TypedDict, total=False):
    vouchers: List[Dict[str, Any]]
    monthly_voucher_total: int
    conversion_ratio: int
    months: int
    monthly_limit: int
    total_limit: int
    target_budget: int


class RecommendationReview(TypedDict):
    required_ids: list[str]
    missing_evidence_ids: list[str]
    unavailable_device_terms: list[str]
    model_required_ids: list[str]
    source: Literal["openrouter", "local_rules"]


def _append_trace(
    existing: List[Dict[str, Any]] | None,
    incoming: List[Dict[str, Any]] | None,
) -> List[Dict[str, Any]]:
    combined = [*(existing or []), *(incoming or [])]
    return combined[-30:]


class PlanableAgentState(TypedDict, total=False):
    # Control parameters
    session_id: str
    stage: Literal[
        "validate_profile",
        "vision_chat",
        "recommend_candidates",
        "compose_plans",
        "modify_plan",
        "finalize_plan",
        "counselor_report",
    ]
    active_agent: str
    next_agent: str
    agent_trace: Annotated[List[Dict[str, Any]], _append_trace]
    messages: Annotated[List[Any], add_messages]
    chat_history: List[Dict[str, Any]]

    # Domain state
    profile: UserProfile
    budget: BudgetConfig
    vision_turn_count: int
    vision_summary: Dict[str, Any]
    user_message: str

    # Ontology & RAG context
    ontology_context: Dict[str, Any]
    policy_citations: List[Dict[str, Any]]

    # Artifacts
    candidates: List[Dict[str, Any]]
    candidate_pool: List[Dict[str, Any]]
    candidate_citations: Dict[str, Dict[str, Any]]
    recommendation_review: RecommendationReview
    recommendation_revisions: int
    selected_candidate_ids: List[str]
    plans: List[Dict[str, Any]]
    active_plan_index: int
    current_counts: List[int]
    modification_request: str
    budget_valid: bool
    budget_overflow_amount: int
    budget_retry_count: int
    policy_checklist: List[Dict[str, Any]]
    counselor_report: Dict[str, Any]

    # Output
    assistant_reply: str
    response_source: Literal["openrouter", "local_rules"]
    warnings: List[Dict[str, str]]


# =========================================================================
# Structured Output Schemas for LLM Nodes
# =========================================================================

class VisionTurnOutput(BaseModel):
    reply: str = Field(description="이용자에게 보내는 쉽고 짧은 한국어 답변 (1~2문장)")
    keywords: List[str] = Field(default_factory=list, description="대화에서 추출한 핵심 관심 키워드")
    goals: List[str] = Field(default_factory=list, description="이용자가 말한 꿈·목표 요약")
    needs: List[str] = Field(default_factory=list, description="필요한 지원(교육/기기/이동/모임 등)")
    ready_for_candidates: bool = Field(default=False, description="활동 후보 찾기로 넘어갈 준비가 되었는지 여부")


class CandidateSelectionOutput(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=9, description="제공된 후보 ID만 적합한 순서로 선택")


class CandidateReviewMatch(BaseModel):
    candidate_id: str
    user_quote: str = Field(min_length=2, max_length=100)


class CandidateReviewOutput(BaseModel):
    missing: list[CandidateReviewMatch] = Field(default_factory=list, max_length=2)


class ActivityTitleOutput(BaseModel):
    title: str = Field(default="", max_length=80, description="사용자가 직접 말한 활동 이름. 알아볼 수 없으면 빈 문자열")


class PlanNotesOutput(BaseModel):
    notes: list[str] = Field(max_length=3, description="각 조합에 대한 짧은 정성적 도움말")


class CounselorAnalysisOutput(BaseModel):
    summary: str = Field(max_length=400, description="상담원이 한눈에 파악할 수 있는 이용자 욕구 및 계획 요약 (2~3문장)")
    desired_goals: list[str] = Field(default_factory=list, max_length=5, description="대화에서 이용자가 직접 언급한 희망 목표")
    counseling_points: list[str] = Field(default_factory=list, max_length=5, description="상담 시 확인하거나 안내해야 할 핵심 사항")
