"""Step 01 Profile & Budget schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ProfileUpdateRequest(BaseModel):
    writer_role: str = Field(default="본인")
    birth_date: str = Field(default="", description="YYYY-MM-DD")
    sido: str = Field(default="")
    sigungu: str = Field(default="")
    sigungu_code: str = Field(default="")
    welfare_center: str = Field(default="")
    primary_disability: str = Field(default="", description="D01~D15, D99 또는 한국어명")
    secondary_disabilities: List[str] = Field(default_factory=list)
    severity: Literal["중증", "경증"] = Field(default="중증")
    income_bracket: Literal["basic_livelihood", "near_poverty", "general"] = Field(default="general")


class VoucherSelectionItem(BaseModel):
    id: Literal["activity", "day", "after", "rehab"]
    selected: bool = True
    option: str = ""                 # 예: "0"~"14"(활동지원 1~15구간), "기본형"/"확장형", "다형"~"마형", "manual"
    mode: str = "ref"                # "ref" | "manual" | "unknown"
    manual_amount: Optional[int] = None


class BudgetUpdateRequest(BaseModel):
    vouchers: List[VoucherSelectionItem] = Field(default_factory=list)
    conversion_ratio: int = Field(default=20, ge=10, le=20)
    months: int = Field(default=6, ge=1, le=24)
    target_budget: Optional[int] = Field(default=None, ge=0)
    target_pct: Optional[int] = Field(default=80, ge=10, le=100)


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
