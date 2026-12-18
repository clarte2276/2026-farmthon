"""Step 02 Vision Chat schemas."""

from __future__ import annotations

from typing import Any, Dict

from pydantic import BaseModel, ConfigDict, Field


class VisionChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)


class VisionChatResponse(BaseModel):
    session_id: str
    reply: str
    turn_count: int
    vision_summary: Dict[str, Any]
    ready_for_candidates: bool
