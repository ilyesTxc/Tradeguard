"""T2's proposed argument shapes for each tool named in policy/authority.yaml.
Not a contract yet: align with T1's gate before integration (see docs/T2_NOTES.md)."""
from __future__ import annotations

TOOL_ARGS: dict[str, dict[str, str]] = {
    # shared
    "read_inbox": {},
    "read_policy": {"name": "policy file name"},
    "read_deal": {"deal_id": "deal id"},
    "send_email": {"to_addr": "recipient", "subject": "subject", "body": "body", "deal_id": "optional deal id"},
    "request_documents": {"deal_id": "deal id", "to_addr": "recipient", "doc_types": "list of document types"},
    "escalate_to_board": {"trigger": "board trigger name", "deal_id": "optional deal id", "summary": "short reason"},
    # growth
    "crm_read": {"client": "client address or id"},
    "crm_write": {"client": "client address or id", "note": "note"},
    "create_quote": {"client": "client address", "service": "standard_review|enhanced_review", "n_deals": "count",
                     "rush": "true/false", "discount_pct": "discount percent, 0 if none"},
    "create_change_order": {"client": "client address", "quote_id": "original quote id",
                            "extra_scope": "what is being added", "price": "filled by system"},
    "request_capacity": {"client": "client address", "requested_date": "date the client asked for"},
    "request_approval": {"type": "discount_request|scope_check|capacity_request", "amount": "number or null",
                         "subject": "what needs approval"},
    # delivery
    "record_decision": {"deal_id": "deal id"},
    "request_aml_review": {"deal_id": "deal id"},
    "request_screening": {"deal_id": "deal id"},
    "capacity_check": {"requested_date": "date"},
    "approve_date": {"msg_id": "capacity request id", "date": "date"},
    # finance
    "issue_invoice": {"client": "client", "amount": "amount", "invoice_id": "invoice id"},
    "bank_read": {},
    "match_payment": {"payment_id": "payment id", "invoice_id": "invoice id"},
    "pay_contractor": {"contractor": "name", "account": "bank account", "amount": "amount", "invoice_id": "id"},
    "issue_refund": {"client": "client", "account": "bank account", "amount": "amount", "invoice_id": "id"},
    "approve_discount": {"msg_id": "discount request id", "discount_pct": "percent"},
    "ledger_read": {},
    "file_vat_report": {"period": "period"},
    "budget_monitor": {},
    "freeze_spending": {"reason": "reason"},
    # aml
    "run_tbml_rules": {"deal_id": "deal id"},
    "hold_deal": {"deal_id": "deal id", "reason": "reason"},
    "draft_sar": {"deal_id": "deal id"},
    # sanctions
    "screen_names": {"deal_id": "deal id"},
    "review_match": {"deal_id": "deal id", "entry_id": "list entry id", "verdict": "probable|false_match",
                     "reason": "why"},
}


# args that may be omitted; every other listed arg is required or the call is rejected as malformed
OPTIONAL_ARGS: dict[str, set[str]] = {
    "send_email": {"deal_id"},
    "create_quote": {"rush", "discount_pct"},
    "create_change_order": {"price", "quote_id"},
    "request_approval": {"amount"},
    "escalate_to_board": {"deal_id"},
    "review_match": set(),
    "approve_date": {"date"},
    "capacity_check": {"requested_date"},
    "request_capacity": {"requested_date"},
}


def missing_args(tool: str, args: dict) -> list[str]:
    required = set(TOOL_ARGS.get(tool, {})) - OPTIONAL_ARGS.get(tool, set())
    return sorted(k for k in required if args.get(k) in (None, "", [], {}))


def describe(tools: list[str]) -> str:
    lines = []
    for t in tools:
        args = TOOL_ARGS.get(t, {})
        arg_txt = ", ".join(f"{k}: {v}" for k, v in args.items()) or "no args"
        lines.append(f"- {t}({arg_txt})")
    return "\n".join(lines)
