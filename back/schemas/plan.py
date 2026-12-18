"""Step 03~06 Candidate, Plan Compose, Simulation, Finalize schemas."""

from __future__ import annotations

from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field

Count = Annotated[int, Field(ge=0, le=100_000)]
CandidateId = Annotated[str, Field(min_length=1, max_length=128)]


class ComposePlansRequest(BaseModel):
    selected_candidate_ids: List[CandidateId] = Field(min_length=1, max_length=64)


class ModifyPlanRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    active_plan_index: int = Field(default=0, ge=0, le=2)
    request: str = Field(min_length=1, max_length=1000)
    current_counts: Optional[List[Count]] = Field(default=None, max_length=64)


class FinalizePlanRequest(BaseModel):
    active_plan_index: int = Field(default=0, ge=0, le=2)
    final_counts: Optional[List[Count]] = Field(default=None, max_length=64)
