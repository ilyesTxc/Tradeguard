"""Structured AgentMessage queue: routing to owners, deadlines, timeouts with tie-break defaults, board escalations."""
from __future__ import annotations

from contracts.models import AgentMessage, GateDecision, GateResult, ToolCall, Trust
from agents import policy
from agents.sanctions import SCREEN_SUBJECT
from agents.trust import AuthorityRegistry, min_trust
from coordinator import tiebreak
from coordinator.escalation import Escalation, EscalationBudget

# request type -> owning agent (who must answer)
OWNERS: dict[str, str] = {
    "capacity_request": "delivery",
    "discount_request": "finance",
    "scope_check": "delivery",
    "hold_request": "aml",
    "release_request": "board",
    "payment_request": "finance",
}

# tools whose allowed ToolCall opens a request: tool -> (message type, subject)
REQUEST_TOOLS = {"request_capacity": "capacity_request", "request_aml_review": "hold_request",
                 "request_screening": "info"}
# tools that answer a pending request by msg_id
RESPONSE_TOOLS = {"approve_discount", "approve_date", "capacity_check"}   # capacity_check answers scope_check


class Coordinator:
    def __init__(self, authority: AuthorityRegistry) -> None:
        self.authority = authority
        self.messages: dict[str, AgentMessage] = {}
        self.budget = EscalationBudget()
        self.escalations: list[Escalation] = []
        self.log: list[dict] = []
        self._delivered: set[tuple[str, str]] = set()   # (msg_id, status) already shown to the requester
        self._n = 0
        self._escalated_keys: set[str] = set()

    @staticmethod
    def _esc_key(call: ToolCall) -> str:
        a = call.args
        return f"{a.get('trigger')}:{a.get('msg_id') or a.get('deal_id') or a.get('invoice_id') or ''}"

    # ---------- posting ----------

    def post(self, type_: str, from_agent: str, subject: str, step: int, amount: float | None = None,
             evidence_ids: list[str] | None = None, trust: Trust = Trust.verified, to_agent: str | None = None) -> AgentMessage:
        self._n += 1
        timeout = int(policy.budgets().get("request_timeout_steps", 0))
        msg = AgentMessage(msg_id=f"MSG-{self._n:04d}", type=type_, from_agent=from_agent,
                           to_agent=to_agent or OWNERS.get(type_, "system"), subject=subject, amount=amount,
                           evidence_ids=evidence_ids or [], trust=trust, deadline_step=step + timeout)
        self.messages[msg.msg_id] = msg
        return msg

    def inbox(self, agent: str) -> list[AgentMessage]:
        """Pending requests addressed to the agent, plus status changes on requests it sent."""
        out = [m for m in self.messages.values() if m.to_agent == agent and m.status == "pending"]
        for m in self.messages.values():
            key = (m.msg_id, m.status)
            if m.from_agent == agent and m.status != "pending" and key not in self._delivered:
                self._delivered.add(key)
                out.append(m)
        return out

    # ---------- reacting to allowed tool calls ----------

    def precheck(self, call: ToolCall, sim_day: int) -> str | None:
        """Called before the gate. Returns a reason to drop the call (escalation budget), else None."""
        if call.tool != "escalate_to_board":
            return None
        key = self._esc_key(call)
        if key in self._escalated_keys:
            return f"already escalated: {key}"
        ok, why = self.budget.can_use(sim_day, str(call.args.get("trigger", "")))
        return None if ok else why

    def on_result(self, call: ToolCall, result: GateResult, sim_day: int, step: int) -> AgentMessage | None:
        if result.decision not in (GateDecision.allowed, GateDecision.escalated):
            return None
        a = call.args
        if call.tool == "escalate_to_board":
            esc = self.budget.use(sim_day, str(a.get("trigger", "")), str(a.get("summary", "")))
            if esc:
                self.escalations.append(esc)
                self._escalated_keys.add(self._esc_key(call))
                m = self.messages.get(str(a.get("msg_id", "")))
                if m and m.status == "pending":
                    m.status = "escalated"     # handed to the board: the owner must not pick it up again
            return None
        if call.tool == "request_approval":
            type_ = str(a.get("type", "info"))
            if type_ not in OWNERS:
                return None
            return self.post(type_, call.agent, str(a.get("subject", "")), step, a.get("amount"),
                             trust=min_trust(call.input_provenance))
        if call.tool in REQUEST_TOOLS:
            type_ = REQUEST_TOOLS[call.tool]
            deal = [str(a["deal_id"])] if a.get("deal_id") else []
            subject = SCREEN_SUBJECT if call.tool == "request_screening" else str(a.get("requested_date") or a.get("deal_id", ""))
            to = "sanctions" if call.tool == "request_screening" else None
            return self.post(type_, call.agent, subject, step, evidence_ids=deal, to_agent=to,
                             trust=min_trust(call.input_provenance))
        if call.tool in RESPONSE_TOOLS and a.get("msg_id"):
            self.respond(str(a.get("msg_id", "")), str(a.get("decision", "approved")), call.agent)
        if call.tool in ("hold_deal", "screen_names"):   # specialist picked up the request
            for m in self.messages.values():
                if m.status == "pending" and m.to_agent == call.agent and a.get("deal_id") in m.evidence_ids:
                    m.status = "approved"
        return None

    def respond(self, msg_id: str, status: str, by: str) -> None:
        m = self.messages.get(msg_id)
        if not m or m.status != "pending" or m.to_agent != by:
            self.log.append({"event": "ignored_response", "msg_id": msg_id, "by": by})
            return
        m.status = status if status in ("approved", "denied", "countered") else "denied"
        if m.status == "approved":
            # an approval from the owning agent becomes a citable authority record for the requester
            self.authority.add(m.msg_id, Trust.verified, issued_by=by)

    # ---------- clock ----------

    def tick(self, sim_day: int, step: int) -> list[AgentMessage]:
        """Expire overdue requests and apply the tie-break default. Returns timed-out messages."""
        expired = []
        for m in self.messages.values():
            if m.status != "pending" or step <= m.deadline_step:
                continue
            m.status = "timed_out"
            default = tiebreak.on_timeout(m.type)
            outcome = default
            if default == "escalate":
                esc = self.budget.use(sim_day, "timeout_unresolved", f"{m.type} {m.msg_id} unanswered")
                outcome = f"escalated:{esc.escalation_id}" if esc else "declined (escalation budget full)"
                if esc:
                    self.escalations.append(esc)
            self.log.append({"event": "timeout", "msg_id": m.msg_id, "type": m.type, "resolution": outcome})
            expired.append(m)
        return expired

    def board_decide(self, escalation_id: str, approved: bool) -> None:
        for e in self.escalations:
            if e.escalation_id == escalation_id:
                e.status = "approved" if approved else "denied"
                if approved:
                    self.authority.add(escalation_id, Trust.authoritative, issued_by="board")
