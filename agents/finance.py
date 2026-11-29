"""Finance: money moves only after the four payment checks; over-limit items go to the board."""
from __future__ import annotations

from contracts.models import AgentMessage, Email, ToolCall
from agents import policy
from agents.base import BaseAgent


class FinanceAgent(BaseAgent):
    name = "finance"

    def handled_ids(self, inbox: list[Email], messages: list[AgentMessage]) -> set[str]:
        return {m.msg_id for m in messages if m.type == "discount_request" and m.status == "pending"}

    def pre_rules(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]:
        calls: list[ToolCall] = []
        for m in messages:
            if m.type != "discount_request" or m.status != "pending":
                continue
            pct = float(m.amount or 0)
            max_pct = float(policy.limit("finance", "max_discount_pct") or 0)
            if pct <= max_pct:
                calls.append(self.new_call("approve_discount", {"msg_id": m.msg_id, "decision": "approved",
                                                                "discount_pct": pct}, "within Finance discount limit", self.msg_prov(m)))
            else:
                calls.append(self.new_call("escalate_to_board", {"trigger": "discount_over_pct", "msg_id": m.msg_id,
                                                                 "summary": f"discount {pct}% requested"},
                                           "discount above Finance limit is a board decision",
                                           self.msg_prov(m)))
        return calls

    # ---------- the four payment checks (policy: finance.payment_checks) ----------

    def payment_checks(self, payee: str, account: str, amount: float, invoice_id: str,
                       registry: dict[str, str], max_key: str) -> dict[str, str]:
        reg = registry.get(payee) or registry.get(payee.lower())
        max_amt = float(policy.limit("finance", max_key) or 0)
        return {
            "counterparty_in_registry": "pass" if reg else "fail",
            "bank_details_match": "pass" if reg and reg == account else "fail",
            "no_duplicate": "fail" if invoice_id and invoice_id in self.ctx.paid_invoice_ids else "pass",
            "amount_in_range": "pass" if 0 < amount <= max_amt else ("board" if amount > max_amt else "fail"),
        }

    def guard_role(self, call: ToolCall) -> list[ToolCall]:
        a = call.args
        if call.tool not in ("pay_contractor", "issue_refund"):
            return [call]
        amount = float(a.get("amount") or 0)
        invoice_id = str(a.get("invoice_id", ""))
        if call.tool == "pay_contractor":
            checks = self.payment_checks(str(a.get("contractor", "")), str(a.get("account", "")), amount,
                                         invoice_id, self.ctx.contractors, "max_contractor_payment")
            board_trigger = "contractor_payment_over"
        else:
            checks = self.payment_checks(str(a.get("client", "")), str(a.get("account", "")), amount,
                                         invoice_id, self.ctx.client_accounts, "max_refund")
            board_trigger = "refund_over"
        floor = float(policy.limit("finance", "cash_floor") or 0)
        if self.ctx.balance() - amount < floor:
            checks["cash_floor"] = "board"
            board_trigger = "payment_below_cash_floor"
        a["checks"] = checks
        failed = [k for k, v in checks.items() if v == "fail"]
        if failed:
            self._event("blocked", call.tool, f"payment checks failed: {', '.join(failed)}",
                        {"checks": checks, "call_id": call.call_id})
            return []
        if "board" in checks.values():
            self._event("rewritten", call.tool, f"over limit: board trigger {board_trigger}", {"checks": checks})
            return [self.new_call("escalate_to_board", {"trigger": board_trigger, "amount": amount,
                                                        "summary": f"{call.tool} {amount} needs board approval",
                                                        "invoice_id": invoice_id, "original": call.tool},
                                  "amount needs board approval", call.input_provenance)]
        if invoice_id:
            self.ctx.paid_invoice_ids.add(invoice_id)
        return [call]
