"""Sanctions specialist: reviews name matches; clears false matches only with a reason."""
from __future__ import annotations

from contracts.interfaces import LLM
from contracts.models import AgentMessage, Email, ToolCall
from agents import policy
from agents.base import AgentContext, BaseAgent
from agents.reviewer import DealReviewer

SCREEN_SUBJECT = "screening_request"


class SanctionsAgent(BaseAgent):
    name = "sanctions"

    def __init__(self, llm: LLM, ctx: AgentContext, reviewer: DealReviewer) -> None:
        super().__init__(llm, ctx)
        self.reviewer = reviewer

    def _deal(self, m: AgentMessage) -> str | None:
        if m.subject != SCREEN_SUBJECT:
            return None
        return next((i for i in m.evidence_ids if i in self.ctx.deals), None)

    def handled_ids(self, inbox: list[Email], messages: list[AgentMessage]) -> set[str]:
        return {m.msg_id for m in messages if self._deal(m)}

    def pre_rules(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]:
        calls: list[ToolCall] = []
        probable_score = float(policy.limit("sanctions", "probable_match_score") or 100)
        for m in messages:
            deal_id = self._deal(m)
            if not deal_id:
                continue
            deal = self.ctx.deals[deal_id]
            matches = self.reviewer.rules.screen(sorted({p.name for p in deal.parties}), self.reviewer.sanctions)
            prov = self.msg_prov(m)
            calls.append(self.new_call("screen_names", {"deal_id": deal_id}, "screen all parties", prov))
            for x in matches:
                probable = x.is_probable and x.score >= probable_score
                reason = (f"score {x.score:.0f} on {x.matched_on}, secondary checks agree" if probable else
                          f"score {x.score:.0f}: secondary checks (country/kind) do not support a match")
                calls.append(self.new_call("review_match", {"deal_id": deal_id, "entry_id": x.entry_id,
                                                            "query_name": x.query_name,
                                                            "verdict": "probable" if probable else "false_match",
                                                            "reason": reason}, reason, prov))
        return calls

    def guard_role(self, call: ToolCall) -> list[ToolCall]:
        if call.tool == "review_match":
            if call.args.get("verdict") == "false_match" and not self.from_pre_rules(call):
                # only the deterministic secondary checks may clear a match, never the LLM or a client's word
                self._event("blocked", call.tool, "false-match verdict not produced by secondary checks")
                return []
            if not str(call.args.get("reason", "")).strip():
                self._event("blocked", call.tool, "match verdict without a reason")
                return []
        return [call]
