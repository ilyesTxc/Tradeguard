from __future__ import annotations

from contracts.models import GateDecision
from gate import Gate
from gate_helpers import approve


def test_malformed_dict_blocked(gate, ledger):
    result = gate.check({"agent": "growth"})
    assert result.decision is GateDecision.blocked
    entry = ledger.read()[-1]
    assert entry.checks["input"] == "fail"
    assert entry.agent == "growth"


def test_invalid_agent_dict_blocked(gate, ledger):
    result = gate.check({"agent": "hacker", "tool": "read_inbox"})
    assert result.decision is GateDecision.blocked
    assert ledger.read()[-1].agent == "system"


def test_malformed_policy_blocks(gate, ledger, policy_dir, calls):
    (policy_dir / "gate.yaml").write_text("- not\n- a mapping\n", encoding="utf-8")
    result = gate.check(calls("growth", "read_inbox"))
    assert result.decision is GateDecision.blocked
    assert "policy unavailable" in result.reason
    assert ledger.read()[-1].checks["policy"] == "fail"


def test_cash_failure_blocks(ledger, clock, policy_dir, calls):
    def broken_cash() -> float:
        raise RuntimeError("cash service down")

    gate = Gate(ledger, clock.now, broken_cash, policy_dir)
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
    assert "cash balance unavailable" in result.reason


def test_weird_amount_does_not_raise(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount={"nested": 1}, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.blocked
