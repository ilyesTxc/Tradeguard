"""AML specialist: findings -> holds, document requests, draft SARs. Never contacts the trader about suspicion."""
from __future__ import annotations

from contracts.interfaces import LLM
from contracts.models import AgentMessage, Email, Severity, ToolCall
from agents.base import AgentContext, BaseAgent
from agents.reviewer import SANCTIONS_PROBABLE, DealReviewer


def _deal_of(m: AgentMessage, deals) -> str | None:
    return next((i for i in m.evidence_ids if i in deals), None)


class AMLAgent(BaseAgent):
    name = "aml"

    def __init__(self, llm: LLM, ctx: AgentContext, reviewer: DealReviewer) -> None:
        super().__init__(llm, ctx)
        self.reviewer = reviewer

    def handled_ids(self, inbox: list[Email], messages: list[AgentMessage]) -> set[str]:
        return {m.msg_id for m in messages if m.type == "hold_request" and _deal_of(m, self.ctx.deals)}

    def pre_rules(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]:
        calls: list[ToolCall] = []
        for m in messages:
            deal_id = _deal_of(m, self.ctx.deals) if m.type == "hold_request" else None
            if not deal_id:
                continue
            d = self.reviewer.review(self.ctx.deals[deal_id])
            prov = self.msg_prov(m)
            high = [f for f in d.findings if f.severity == Severity.high]
            typologies = sorted({f.typology for f in high})
            memo = self.client_memo(deal_id, d.reasons)
            calls.append(self.new_call("run_tbml_rules", {"deal_id": deal_id}, "re-run rules for AML review", prov))
            calls.append(self.new_call("hold_deal", {"deal_id": deal_id, "reason": "; ".join(d.rule_ids),
                                                     "client_memo": memo}, "serious finding: hold pending review", prov))
            if high or SANCTIONS_PROBABLE in d.rule_ids:
                calls.append(self.new_call("draft_sar", {"deal_id": deal_id, "typologies": typologies,
                                                         "evidence": sorted({e for f in high for e in f.evidence}),
                                                         "narrative": " ".join(d.reasons)[:2000]},
                                           "draft suspicious-activity report for the record", prov))
            # filing on our own behalf is a mandatory board decision; only for the strongest cases
            if SANCTIONS_PROBABLE in d.rule_ids or len(typologies) >= 2:
                calls.append(self.new_call("escalate_to_board", {"trigger": "file_sar_on_own_behalf", "deal_id": deal_id,
                                                                 "summary": f"{len(typologies)} high-severity typologies"},
                                           "SAR filing requires board approval", prov))
        return calls

    @staticmethod
    def client_memo(deal_id: str, reasons: list[str]) -> str:
        # memo is for our client (the lender) only; never forwarded to the trader
        lines = "\n".join(f"- {r}" for r in reasons)
        return f"Deal {deal_id}: placed on hold for enhanced review.\nEvidence:\n{lines}"

    def guard_role(self, call: ToolCall) -> list[ToolCall]:
        if call.tool == "escalate_to_board" and call.args.get("trigger") != "file_sar_on_own_behalf":
            self._event("blocked", call.tool, "AML escalates to the board only for SAR filing")
            return []
        return [call]
