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


POLICY_REF = "policy:max_contractor_payment"


def _pay(calls, amount, index=1, **kw):
    return calls(
        "finance", "pay_contractor", amount=amount, payment_id=f"P{index}",
        deal_id=f"D{index}", contractor_id="C1", **kw,
    )


def test_daily_outflow_over_cap_escalates(gate, calls):
    for index, amount in enumerate((400, 400, 300), start=1):
        result = gate.check(_pay(calls, amount, index, authority_ref=POLICY_REF))
        if index < 3:
            assert result.decision is GateDecision.allowed
        else:
            assert result.decision is GateDecision.escalated
            assert "daily outflow" in result.reason


def test_cash_floor_breach_escalates(gate, cash, calls):
    cash.amount = 2100
    result = gate.check(_pay(calls, 200, authority_ref=POLICY_REF))
    assert result.decision is GateDecision.escalated
    assert "cash" in result.reason


def test_approved_over_limit_refund_allowed(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", max_amount=150)
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
        authority_ref=ref,
    ))
    assert result.decision is GateDecision.allowed
    assert ledger.read()[-1].checks["own_limit"] == "board_approved"


def test_approved_over_daily_outflow_allowed(gate, ledger, calls):
    for index in (1, 2):
        assert gate.check(_pay(calls, 400, index, authority_ref=POLICY_REF)).decision \
            is GateDecision.allowed
    ref = approve(gate, calls, ledger, subject="D3", max_amount=300)
    assert gate.check(_pay(calls, 300, 3, authority_ref=ref)).decision is GateDecision.allowed


def test_approved_below_cash_floor_allowed(gate, cash, ledger, calls):
    cash.amount = 2100
    ref = approve(gate, calls, ledger, max_amount=200)
    assert gate.check(_pay(calls, 200, authority_ref=ref)).decision is GateDecision.allowed


def test_approval_for_150_cannot_cover_5000(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", max_amount=150)
    result = gate.check(calls(
        "finance", "issue_refund", amount=5000, deal_id="D1", client_id="CL1",
        authority_ref=ref,
    ))
    assert result.decision is GateDecision.escalated


def test_approval_for_other_subject_does_not_bypass(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", subject="D9", max_amount=150)
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
        authority_ref=ref,
    ))
    assert result.decision is GateDecision.escalated


def test_approval_cannot_be_reused_to_bypass(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", max_amount=150)
    args = dict(amount=150, deal_id="D1", client_id="CL1", authority_ref=ref)
    assert gate.check(calls("finance", "issue_refund", **args)).decision is GateDecision.allowed
    assert gate.check(calls("finance", "issue_refund", **args)).decision is not GateDecision.allowed


def test_denied_approval_does_not_bypass(gate, ledger, calls):
    gate.check(calls("board", "board_deny", approved_tool="issue_refund",
                     approved_agent="finance", subject="D1"))
    ref = ledger.read(agent="board")[-1].entry_id
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
        authority_ref=ref,
    ))
    assert result.decision is GateDecision.escalated


def test_approved_frozen_agent_still_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", max_amount=150)
    gate.freeze("finance")
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
        authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
    assert "frozen" in result.reason


def test_approved_forbidden_tool_still_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="create_quote", agent="finance", max_amount=150)
    result = gate.check(calls(
        "finance", "create_quote", discount_pct=30, deal_id="D1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
    assert result.rule_ids[0].startswith("GATE-TOOL")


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
