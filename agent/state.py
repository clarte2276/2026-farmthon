"""LangGraph state TypedDicts and Pydantic structured output schemas."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict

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
    ]
    messages: Annotated[List[Any], add_messages]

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
    selected_candidate_ids: List[str]
    plans: List[Dict[str, Any]]
    active_plan_index: int
    current_counts: List[int]
    modification_request: str
    budget_valid: bool
    budget_overflow_amount: int
    budget_retry_count: int
    policy_checklist: List[Dict[str, Any]]

    # Output
    assistant_reply: str
    response_source: Literal["openrouter", "local_rules"]
    warnings: List[Dict[str, str]]


# =========================================================================
# Structured Output Schemas for LLM Nodes
# =========================================================================

class VisionTurnOutput(BaseModel):
    reply: str = Field(description="이용자에게 보내는 따뜻하고 쉬운 한국어 답변 (2~3문장)")
    keywords: List[str] = Field(default_factory=list, description="대화에서 추출한 핵심 관심 키워드")
    goals: List[str] = Field(default_factory=list, description="이용자가 말한 꿈·목표 요약")
    needs: List[str] = Field(default_factory=list, description="필요한 지원(교육/기기/이동/모임 등)")
    ready_for_candidates: bool = Field(default=False, description="활동 후보 찾기로 넘어갈 준비가 되었는지 여부")


class PolicyCitationSchema(BaseModel):
    chunk_id: Optional[str] = None
    program_name: Optional[str] = None
    source_file: Optional[str] = None
    page_num: Optional[str] = None
    section_title: Optional[str] = None
    excerpt: Optional[str] = None


class CandidateItemSchema(BaseModel):
    id: str
    title: str
    category: str
    source_type: Literal["activity", "assistive_device", "welfare_service"]
    description: str
    unit_price: int = Field(ge=0)
    unit_label: str = Field(default="회")
    schedule_hint: str = Field(default="")
    expected_gain: str = Field(default="")
    related_to_vision: bool = Field(default=True)
    ontology_badges: List[str] = Field(default_factory=list)
    device_id: Optional[str] = None
    service_id: Optional[str] = None
    policy_citation: Optional[PolicyCitationSchema] = None


class CandidateListOutput(BaseModel):
    candidates: List[CandidateItemSchema]


class PlanItemOutput(BaseModel):
    candidate_id: str
    title: str
    source_type: Literal["activity", "assistive_device", "welfare_service"]
    unit_price: int = Field(ge=0)
    count: int = Field(ge=0)
    unit_label: str = Field(default="회")
    ontology_badges: List[str] = Field(default_factory=list)


class PlanOptionOutput(BaseModel):
    name: str
    strategy: Literal["balanced", "focused", "light"]
    description: str
    tags: List[str] = Field(default_factory=list)
    items: List[PlanItemOutput]
    expected_changes: List[str] = Field(default_factory=list)


class ComposedPlansOutput(BaseModel):
    plans: List[PlanOptionOutput] = Field(min_length=3, max_length=3)


class ModifiedPlanOutput(BaseModel):
    counts: List[int] = Field(description="각 항목의 변경된 이용 횟수 목록 (기존 항목 순서 동일)")
    changed_indices: List[int] = Field(default_factory=list, description="횟수가 바뀐 항목 인덱스")
    explanation: str = Field(description="이용자에게 변경 내용과 예산 영향을 쉽게 설명하는 한국어 메시지")
