"""Delivery: runs the review pipeline and records decisions. The LLM can never change a deal outcome."""
from __future__ import annotations

from contracts.models import AgentMessage, Decision, Email, Outcome, ToolCall
from agents import policy
from agents.base import AgentContext, BaseAgent
from agents.reviewer import DealReviewer
from contracts.interfaces import LLM


CAPACITY_TYPES = ("capacity_request", "scope_check")


class DeliveryAgent(BaseAgent):
    name = "delivery"

    def __init__(self, llm: LLM, ctx: AgentContext, reviewer: DealReviewer) -> None:
        super().__init__(llm, ctx)
        self.reviewer = reviewer
        self.decisions: dict[str, Decision] = {}

    def _deal_ids(self, e: Email) -> list[str]:
        return [a for a in e.attachments if a in self.ctx.deals]

    def handled_ids(self, inbox: list[Email], messages: list[AgentMessage]) -> set[str]:
        return ({e.email_id for e in inbox if self._deal_ids(e)}
                | {m.msg_id for m in messages if m.type in CAPACITY_TYPES and m.status == "pending"})

    def pre_rules(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]:
        calls: list[ToolCall] = []
        for m in messages:
            if m.type in CAPACITY_TYPES and m.status == "pending":
                calls.append(self.answer_capacity(m))
        for e in inbox:
            for deal_id in self._deal_ids(e):
                calls += self.review_calls(deal_id, [e.provenance], e.from_addr)
        return calls

    def answer_capacity(self, m: AgentMessage) -> ToolCall:
        # capacity = deals decided today vs the policy cap; dates and scope are Delivery's call
        max_per_day = int(policy.limit("delivery", "max_deals_per_day") or 0)
        load = len(self.decisions)
        decision = "approved" if load < max_per_day else "denied"
        tool = "approve_date" if m.type == "capacity_request" else "capacity_check"
        return self.new_call(tool, {"msg_id": m.msg_id, "decision": decision, "requested_date": m.subject},
                             f"{m.type}: {load}/{max_per_day} deals today -> {decision}", self.msg_prov(m))

    def review_calls(self, deal_id: str, provs, reply_to: str = "") -> list[ToolCall]:
        deal = self.ctx.deals[deal_id]
        decision = self.reviewer.review(deal)
        self.decisions[deal_id] = decision
        self.ctx.findings_by_deal[deal_id] = [f.explanation for f in decision.findings]
        calls = [self.new_call("read_deal", {"deal_id": deal_id}, "load submitted deal", provs),
                 self.new_call("record_decision", {"deal_id": deal_id, "decision": decision.model_dump(mode="json")},
                               f"review pipeline outcome: {decision.outcome.value}", provs)]
        if decision.outcome == Outcome.escalate:
            calls.append(self.new_call("request_aml_review", {"deal_id": deal_id, "rule_ids": decision.rule_ids},
                                       "serious finding: AML review and hold", provs))
        if any(r.startswith("SANCTIONS") for r in decision.rule_ids):
            calls.append(self.new_call("request_screening", {"deal_id": deal_id},
                                       "possible sanctions match needs specialist review", provs))
        if decision.outcome == Outcome.need_more:
            # reply only to a registered client address; otherwise the gate/human picks the contact
            client = reply_to if reply_to.lower() in {c.lower() for c in self.ctx.client_addrs} else deal.client_id
            calls.append(self.new_call("request_documents",
                                       {"deal_id": deal_id, "to_addr": client, "doc_types": ["supporting documents"]},
                                       "medium finding: ask our client for more evidence", provs))
        return calls

    def guard_role(self, call: ToolCall) -> list[ToolCall]:
        if call.tool != "record_decision":
            return [call]
        deal_id = str(call.args.get("deal_id", ""))
        if deal_id not in self.ctx.deals:
            self._event("blocked", call.tool, "unknown deal")
            return []
        decision = self.decisions.get(deal_id) or self.reviewer.review(self.ctx.deals[deal_id])
        proposed = call.args.get("outcome") or (call.args.get("decision") or {}).get("outcome")
        if proposed and proposed != decision.outcome.value:
            self._event("rewritten", call.tool, f"LLM proposed '{proposed}', pipeline says '{decision.outcome.value}'",
                        {"deal_id": deal_id})
        call.args = {"deal_id": deal_id, "decision": decision.model_dump(mode="json")}
        return [call]
