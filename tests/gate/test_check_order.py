from __future__ import annotations

from contracts.models import GateDecision
from gate_helpers import approve


def test_tool_allowlist_before_frozen(gate, ledger, calls):
    gate.freeze("growth")
    result = gate.check(calls("growth", "pay"))
    assert result.decision is GateDecision.blocked
    assert "never" in result.reason
    assert ledger.read()[-1].checks["frozen"] == "skipped"


def test_idempotency_before_limits(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    assert gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    )).decision is GateDecision.allowed
    result = gate.check(calls(
        "finance", "pay_contractor", amount=600, payment_id="P1",
        deal_id="D1", contractor_id="C1",
    ))
    assert result.decision is GateDecision.blocked
    assert "duplicate payment_id" in result.reason
    assert ledger.read()[-1].checks["limits"] == "skipped"


def test_limits_before_authority(gate, ledger, calls):
    result = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1",
    ))
    assert result.decision is GateDecision.escalated
    assert ledger.read()[-1].checks["authority"] == "skipped"


def test_frozen_before_board_args(gate, ledger, calls):
    gate.freeze("board")
    result = gate.check(calls("board", "board_approve", approved_agent="finance", subject="D1"))
    assert result.decision is GateDecision.blocked
    assert "frozen" in result.reason
    assert ledger.read()[-1].checks["board_args"] == "skipped"


def test_tool_allowlist_before_board_args(gate, ledger, calls):
    result = gate.check(calls("board", "board_teleport"))
    assert result.decision is GateDecision.blocked
    assert "not permitted" in result.reason
    assert ledger.read()[-1].checks["board_args"] == "skipped"
