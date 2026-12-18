"""Step 03~06 Candidate, Plan Compose, Simulation, Finalize schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ComposePlansRequest(BaseModel):
    selected_candidate_ids: List[str] = Field(min_length=1)


class ModifyPlanRequest(BaseModel):
    active_plan_index: int = Field(default=0, ge=0, le=2)
    request: str = Field(min_length=1, max_length=1000)
    current_counts: Optional[List[int]] = None


class FinalizePlanRequest(BaseModel):
    active_plan_index: int = Field(default=0, ge=0, le=2)
    final_counts: Optional[List[int]] = None
