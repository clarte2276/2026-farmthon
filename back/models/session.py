"""ORM models for PlanSession, ChatMessage, and SharedPlan."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from back.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def loads_json(raw: str | None, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


class PlanSession(Base):
    __tablename__ = "plan_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    writer_role: Mapped[str] = mapped_column(String(40), default="본인")
    birth_date: Mapped[str] = mapped_column(String(20), default="")
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sido: Mapped[str] = mapped_column(String(40), default="")
    sigungu: Mapped[str] = mapped_column(String(40), default="")
    sigungu_code: Mapped[str] = mapped_column(String(10), default="")
    welfare_center: Mapped[str] = mapped_column(String(120), default="")
    primary_disability: Mapped[str] = mapped_column(String(20), default="")
    secondary_disabilities_json: Mapped[str] = mapped_column(Text, default="[]")
    severity: Mapped[str] = mapped_column(String(10), default="중증")
    income_bracket: Mapped[str] = mapped_column(String(30), default="general")

    budget_json: Mapped[str] = mapped_column(Text, default="{}")
    vision_summary_json: Mapped[str] = mapped_column(Text, default="{}")
    ontology_context_json: Mapped[str] = mapped_column(Text, default="{}")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    candidates_json: Mapped[str] = mapped_column(Text, default="[]")
    selected_candidate_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    plans_json: Mapped[str] = mapped_column(Text, default="[]")
    active_plan_index: Mapped[int] = mapped_column(Integer, default=0)
    policy_checklist_json: Mapped[str] = mapped_column(Text, default="[]")
    policy_citations_json: Mapped[str] = mapped_column(Text, default="[]")
    share_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="draft")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("plan_sessions.id", ondelete="CASCADE"), index=True)
    step: Mapped[str] = mapped_column(String(20), default="vision")  # vision | simulation
    role: Mapped[str] = mapped_column(String(20), default="user")    # user | assistant
    content: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped[PlanSession] = relationship(back_populates="messages")


class SharedPlan(Base):
    __tablename__ = "shared_plans"

    share_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("plan_sessions.id", ondelete="CASCADE"), index=True)
    plan_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    policy_checklist_json: Mapped[str] = mapped_column(Text, default="[]")
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: _utcnow() + timedelta(days=30),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
