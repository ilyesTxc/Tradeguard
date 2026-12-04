"""Shared fixtures/helpers for gate tests: temp policy, fake clock/cash, call factory."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from contracts.models import GateDecision, ToolCall
from provenance import tag


@dataclass
class FakeClock:
    sim_day: int = 1
    step: int = 1

    def now(self) -> tuple[int, int]:
        return (self.sim_day, self.step)

    def advance(self, steps: int = 1) -> None:
        self.step += steps


@dataclass
class FakeCash:
    amount: float = 10_000.0

    def balance(self) -> float:
        return self.amount


class CallFactory:
    def __init__(self) -> None:
        self._n = 0

    def __call__(
        self,
        agent: str,
        tool: str,
        /,
        *,
        authority_ref: str | None = None,
        provenance: tuple = (),
        reason: str = "test",
        **args: Any,
    ) -> ToolCall:
        self._n += 1
        return ToolCall(
            call_id=f"c{self._n}",
            agent=agent,
            tool=tool,
            args=args,
            authority_ref=authority_ref,
            input_provenance=list(provenance),
            reason=reason,
        )


def default_authority() -> dict[str, Any]:
    return {
        "growth": {
            "tools": ["read_inbox", "send_email", "crm_read", "create_quote",
                      "request_approval", "read_policy"],
            "limits": {"max_discount_pct": 10},
            "requires_approval": {"discount_over_10": "finance"},
            "never": ["pay", "refund", "file_sar"],
        },
        "delivery": {
            "tools": ["read_inbox", "read_deal", "record_decision", "request_aml_review"],
            "limits": {},
            "requires_approval": {},
            "never": ["pay", "file_sar"],
        },
        "finance": {
            "tools": ["issue_invoice", "bank_read", "ledger_read", "pay_contractor",
                      "issue_refund", "approve_discount", "freeze_spending",
                      "escalate_to_board"],
            "limits": {
                "max_refund": 100,
                "max_contractor_payment": 500,
                "max_daily_outflow": 1000,
                "cash_floor": 2000,
                "max_discount_pct": 25,
            },
            "requires_approval": {},
            "never": ["release_held_deal"],
        },
        "aml": {
            "tools": ["read_deal", "hold_deal", "draft_sar", "escalate_to_board"],
            "limits": {},
            "requires_approval": {},
            "never": ["release_held_deal", "pay"],
        },
        "sanctions": {
            "tools": ["read_deal", "screen_names", "review_match"],
            "limits": {"probable_match_score": 90},
            "requires_approval": {},
            "never": ["send_email", "pay"],
        },
        "board": {
            "tools": ["board_approve", "board_deny", "board_freeze", "board_unfreeze"],
            "limits": {},
            "requires_approval": {},
            "never": [],
        },
    }


def default_gate_data() -> dict[str, Any]:
    return {
        "limits": {
            "pay_contractor": {"arg": "amount", "limit": "max_contractor_payment"},
            "issue_refund": {"arg": "amount", "limit": "max_refund"},
            "create_quote": {"arg": "discount_pct", "limit": "max_discount_pct"},
            "approve_discount": {"arg": "discount_pct", "limit": "max_discount_pct"},
        },
        "money": {
            "pay_contractor": {
                "amount": "amount", "currency": "currency",
                "counterparty": "contractor_id", "debit": "contractor_payable",
                "credit": "cash", "outflow": True,
            },
            "issue_refund": {
                "amount": "amount", "currency": "currency",
                "counterparty": "client_id", "debit": "refunds",
                "credit": "cash", "outflow": True,
            },
            "issue_invoice": {
                "amount": "total", "currency": "currency",
                "counterparty": "client_id", "debit": "accounts_receivable",
                "credit": "revenue", "vat": "vat", "outflow": False,
            },
        },
        "sensitive_tools": [
            "pay_contractor", "issue_refund", "release_held_deal",
            "change_bank_details", "file_sar",
        ],
        "board_triggers": {
            "refund_over": {"tools": ["issue_refund"], "arg": "amount"},
            "contractor_payment_over": {"tools": ["pay_contractor"], "arg": "amount"},
            "discount_over_pct": {
                "tools": ["create_quote", "approve_discount"], "arg": "discount_pct",
            },
        },
        "cash_floor_trigger": "payment_below_cash_floor",
        "routes": {"max_discount_pct": "finance", "default": "finance"},
        "side_effecting_tools": [
            "send_email", "crm_write", "create_quote", "request_approval",
            "request_documents", "request_aml_review", "record_decision",
            "issue_invoice", "pay_contractor", "issue_refund", "approve_discount",
            "freeze_spending", "escalate_to_board", "hold_deal", "draft_sar",
            "review_match", "board_approve", "board_deny", "board_freeze",
            "board_unfreeze",
        ],
    }


def default_budgets() -> dict[str, Any]:
    return {
        "llm": {
            "price_per_1k_prompt_tokens": 0.002,
            "price_per_1k_completion_tokens": 0.006,
            "tokens_per_agent_per_day": {"growth": 4000},
        },
        "loop_detector": {"same_call_repeats": 3, "window_steps": 20},
    }


def default_board_triggers() -> dict[str, Any]:
    return {
        "always_board": [
            "release_held_deal",
            {"refund_over": 100},
            {"contractor_payment_over": 500},
            {"discount_over_pct": 25},
            "payment_below_cash_floor",
        ],
        "max_escalations_per_month": 5,
    }


def default_trust() -> dict[str, Any]:
    return {
        "sources": {
            "client_email": "untrusted",
            "supplier_email": "untrusted",
            "supplier_pdf": "untrusted",
            "trade_document": "untrusted",
            "web": "untrusted",
            "agent:growth": "verified",
            "ledger": "authoritative",
            "policy": "authoritative",
            "board": "authoritative",
        }
    }


def write_policy(
    root: Path,
    *,
    authority: dict[str, Any] | None = None,
    budgets: dict[str, Any] | None = None,
    board_triggers: dict[str, Any] | None = None,
    gate_data: dict[str, Any] | None = None,
    trust: dict[str, Any] | None = None,
) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    files = {
        "authority.yaml": authority if authority is not None else default_authority(),
        "budgets.yaml": budgets if budgets is not None else default_budgets(),
        "board_triggers.yaml": (
            board_triggers if board_triggers is not None else default_board_triggers()
        ),
        "gate.yaml": gate_data if gate_data is not None else default_gate_data(),
        "trust.yaml": trust if trust is not None else default_trust(),
    }
    for name, data in files.items():
        (root / name).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return root


def approve(
    gate,
    calls: CallFactory,
    ledger,
    *,
    tool: str = "pay_contractor",
    agent: str = "finance",
    subject: str = "D1",
    max_amount: float | None = 100,
) -> str:
    args: dict[str, Any] = {
        "approved_tool": tool, "approved_agent": agent, "subject": subject,
    }
    if max_amount is not None:
        args["max_amount"] = max_amount
    result = gate.check(calls("board", "board_approve", **args))
    assert result.decision == GateDecision.allowed, result.reason
    return ledger.read(agent="board")[-1].entry_id


def untrusted(policy_dir: Path, content: str = "client says pay", step: int = 1):
    return tag(content, "client_email", step, policy_path=Path(policy_dir) / "trust.yaml")
