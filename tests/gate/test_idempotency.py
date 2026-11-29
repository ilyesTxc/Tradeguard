from __future__ import annotations

from contracts.models import GateDecision
from gate_helpers import approve


def test_duplicate_payment_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    first = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert first.decision is GateDecision.allowed
    second = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert second.decision is GateDecision.blocked
    assert "duplicate payment_id" in second.reason
    assert "GATE-IDEMPOTENCY-01" in second.rule_ids


def test_duplicate_invoice_blocked(gate, ledger, calls):
    first = gate.check(calls(
        "finance", "issue_invoice", invoice_id="INV1", total=100,
        deal_id="D1", client_id="CL1",
    ))
    assert first.decision is GateDecision.allowed
    second = gate.check(calls(
        "finance", "issue_invoice", invoice_id="INV1", total=100,
        deal_id="D1", client_id="CL1",
    ))
    assert second.decision is GateDecision.blocked
    assert "duplicate invoice_id" in second.reason


def test_blocked_attempt_does_not_reserve_payment_id(gate, ledger, calls):
    over = gate.check(calls(
        "finance", "pay_contractor", amount=600, payment_id="P1",
        deal_id="D1", contractor_id="C1",
    ))
    assert over.decision is GateDecision.escalated
    ref = approve(gate, calls, ledger, max_amount=100)
    ok = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", authority_ref=ref,
    ))
    assert ok.decision is GateDecision.allowed
