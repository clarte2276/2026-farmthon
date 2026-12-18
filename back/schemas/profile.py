"""Step 01 Profile & Budget schemas."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from agent.plan_rules import DEFAULT_MONTHS, MAX_PLAN_MONTHS


class ProfileUpdateRequest(BaseModel):
    writer_role: str = Field(default="본인", max_length=40)
    birth_date: str = Field(default="", max_length=10, description="YYYY-MM-DD")
    sido: str = Field(default="", max_length=40)
    sigungu: str = Field(default="", max_length=40)
    sigungu_code: str = Field(default="", max_length=10)
    welfare_center: str = Field(default="", max_length=120)
    primary_disability: str = Field(default="", max_length=20, description="D01~D15, D99 또는 한국어명")
    secondary_disabilities: List[Annotated[str, Field(max_length=20)]] = Field(default_factory=list, max_length=16)
    severity: Literal["중증", "경증"] = Field(default="중증")
    income_bracket: Literal["basic_livelihood", "near_poverty", "general"] = Field(default="general")


class VoucherSelectionItem(BaseModel):
    id: Literal["activity", "day", "after", "rehab"]
    selected: bool = True
    option: str = Field(default="", max_length=20)
    mode: Literal["ref", "manual", "unknown"] = "ref"
    manual_amount: Optional[int] = Field(default=None, ge=0, le=999_999_999)


class BudgetUpdateRequest(BaseModel):
    vouchers: List[VoucherSelectionItem] = Field(default_factory=list, max_length=4)
    conversion_ratio: Literal[20] = 20  # older clients may still send the fixed value
    months: int = Field(default=DEFAULT_MONTHS, ge=1, le=MAX_PLAN_MONTHS)
    target_budget: Optional[int] = Field(default=None, ge=0, le=999_999_999_999)
    target_pct: Optional[int] = Field(default=None, ge=10, le=100)


class SessionStateResponse(BaseModel):
    session_id: str
    status: str
    current_step: int
    profile: Dict[str, Any]
    budget: Dict[str, Any]
    ontology_context: Dict[str, Any]
    warnings: List[Dict[str, Any]]
    vision_summary: Dict[str, Any]
    chat_messages: List[Dict[str, Any]]
    candidates: List[Dict[str, Any]]
    selected_candidate_ids: List[str]
    plans: List[Dict[str, Any]]
    active_plan_index: int
    policy_checklist: List[Dict[str, Any]]
    policy_citations: List[Dict[str, Any]]
    share_code: Optional[str] = None
