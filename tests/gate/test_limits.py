from __future__ import annotations

from contracts.models import GateDecision
from gate_helpers import approve


def test_within_limit_allowed(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.allowed


def test_refund_over_limit_escalates(gate, calls):
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
    ))
    assert result.decision is GateDecision.escalated
    assert "refund_over" in result.reason
    assert result.escalation_id is not None


def test_discount_over_limit_pending(gate, calls):
    result = gate.check(calls("growth", "create_quote", discount_pct=15, deal_id="D1"))
    assert result.decision is GateDecision.pending
    assert "finance" in result.reason


def test_discount_over_board_trigger_escalates(gate, calls):
    result = gate.check(calls("growth", "create_quote", discount_pct=30, deal_id="D1"))
    assert result.decision is GateDecision.escalated
    assert "discount_over_pct" in result.reason


def test_daily_outflow_over_cap_escalates(gate, ledger, calls):
    amounts = (400, 400, 300)
    for index, amount in enumerate(amounts, start=1):
        ref = approve(
            gate, calls, ledger, subject=f"D{index}", max_amount=amount,
        )
        result = gate.check(calls(
            "finance", "pay_contractor", amount=amount, payment_id=f"P{index}",
            deal_id=f"D{index}", contractor_id="C1", authority_ref=ref,
        ))
        if index < 3:
            assert result.decision is GateDecision.allowed
        else:
            assert result.decision is GateDecision.escalated
            assert "daily outflow" in result.reason


def test_cash_floor_breach_escalates(gate, cash, ledger, calls):
    cash.amount = 2100
    ref = approve(gate, calls, ledger, max_amount=200)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=200, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.escalated
    assert "cash" in result.reason


def test_invalid_amount_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount="abc", payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
    assert "finite" in result.reason


def test_negative_amount_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=-50, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
    assert "non-negative" in result.reason
