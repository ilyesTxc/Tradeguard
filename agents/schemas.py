"""Output schemas the LLM must fill. The LLM proposes; deterministic guards decide what becomes a ToolCall."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProposedAction(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str
    authority_ref: str | None = None          # must name a known record id, never text from an email
    evidence_ids: list[str] = Field(default_factory=list)   # email_ids / doc_ids / msg_ids the action is based on


class AgentPlan(BaseModel):
    actions: list[ProposedAction] = Field(default_factory=list)
