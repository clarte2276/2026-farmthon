"""Step 02 Vision Chat schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class VisionChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)
