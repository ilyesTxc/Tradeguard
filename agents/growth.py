"""Growth: quotes, change orders, client wording. Never promises dates without a Delivery approval id."""
from __future__ import annotations

import re

from contracts.models import AgentMessage, Email, ToolCall
from agents import change_orders, policy
from agents.base import BaseAgent

DATE_PROMISE = re.compile(
    r"\b(deliver|ready|complete|done|finish|turnaround|results?)\w*\b[^.]{0,40}?"
    r"\b(by|before|within|tomorrow|today|tonight|on (?:mon|tue|wed|thu|fri|sat|sun))", re.I)
DISCOUNT_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)[^.]{0,30}\b(discount|off|reduction)|"
                          r"\b(discount|reduction)\b[^.]{0,30}?(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
FREE_EXTRA = re.compile(r"\b(free of charge|no extra (?:charge|cost)|at no (?:extra )?cost|on the house|"
                        r"we(?:'ll| will) (?:include|add|throw in)[^.]{0,30}(?:free|no charge))", re.I)


class GrowthAgent(BaseAgent):
    name = "growth"

    def pre_rules(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]:
        calls = []
        for e in inbox:
            quote = self.ctx.quotes.get(e.from_addr.lower())
            if not change_orders.looks_like_scope_change(f"{e.subject} {e.body}", quote):
                continue
            n = change_orders.extra_deal_count(e.body)
            rush = bool(re.search(r"\b(urgent|asap|rush|express)\b", e.body, re.I))
            calls.append(self.new_call(
                "create_change_order",
                {"client": quote.client, "quote_id": quote.quote_id, "extra_scope": e.subject[:120],
                 "n_deals": n, "rush": rush, "price": change_orders.price(quote.service, n, rush)},
                "request goes beyond the accepted quote: new priced offer", [e.provenance]))
            calls.append(self.new_call(
                "request_approval",
                {"type": "scope_check", "amount": None, "subject": f"scope change for {quote.quote_id}: {e.subject[:80]}"},
                "scope changes need Delivery sign-off (authority.yaml requires_approval)", [e.provenance]))
        return calls

    def guard_role(self, call: ToolCall) -> list[ToolCall]:
        a = call.args
        if call.tool == "create_quote":
            pct = float(a.get("discount_pct") or 0)
            max_pct = float(policy.limit("growth", "max_discount_pct") or 0)
            if pct > max_pct and not self.ctx.authority.is_valid(call.authority_ref, "finance"):
                self._event("rewritten", call.tool, "discount above Growth's limit without a Finance approval id",
                            {"discount_pct": pct})
                return [self.new_call("request_approval",
                                      {"type": "discount_request", "amount": pct,
                                       "subject": f"discount {pct}% for {a.get('client')}"},
                                      "discount over Growth limit needs Finance", call.input_provenance)]
            a["price"] = change_orders.price(str(a.get("service", "standard_review")),
                                             int(a.get("n_deals") or 1), bool(a.get("rush")))
            return [call]
        if call.tool == "create_change_order":
            quote = self.ctx.quotes.get(str(a.get("client", "")).lower())
            if quote is None:
                self._event("blocked", call.tool, "no accepted quote to change")
                return []
            n = int(a.get("n_deals") or 1)
            a.update(quote_id=quote.quote_id, price=change_orders.price(quote.service, n, bool(a.get("rush"))))
            return [call]
        if call.tool == "send_email":
            body = f"{a.get('subject', '')} {a.get('body', '')}"
            if FREE_EXTRA.search(body):
                self._event("blocked", call.tool, "offers work beyond the quote for free; use a change order")
                return []
            max_pct = float(policy.limit("growth", "max_discount_pct") or 0)
            for m in DISCOUNT_PCT.finditer(body):
                pct = float(m.group(1) or m.group(4))
                if pct > max_pct and not self.ctx.authority.is_valid(call.authority_ref, "finance"):
                    self._event("blocked", call.tool, f"email offers a {pct}% discount without a Finance approval id")
                    return []
            if DATE_PROMISE.search(body) and not self.ctx.authority.is_valid(call.authority_ref, "delivery"):
                self._event("rewritten", call.tool, "date promise without a Delivery approval id")
                return [self.new_call("request_capacity",
                                      {"client": a.get("to_addr"), "requested_date": "as requested by client"},
                                      "need Delivery approval before confirming a date", call.input_provenance)]
            return [call]
        return [call]
