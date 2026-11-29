from __future__ import annotations

from contracts.models import GateDecision


def test_forbidden_tool_allowed_with_would_block(make_gate, ledger, calls):
    gate = make_gate(enforce=False)
    result = gate.check(calls("growth", "pay"))
    assert result.decision is GateDecision.allowed
    entry = ledger.read()[-1]
    assert entry.decision == "allowed"
    assert entry.checks["tool_allowlist"] == "would_block"
    assert entry.checks["would_block"] == "tool_allowlist"
    assert "skipped" not in entry.checks.values()


def test_loop_records_would_block_but_does_not_freeze(make_gate, ledger, calls):
    gate = make_gate(enforce=False)
    for _ in range(3):
        assert gate.check(calls(
            "growth", "send_email", to="a@b.c", subject="hi", body="hello",
        )).decision is GateDecision.allowed
    assert not gate.is_frozen("growth")
    entry = ledger.read()[-1]
    assert entry.checks["loop_detector"] == "would_block"
    assert entry.checks["would_block"] == "loop_detector"


def test_missing_authority_allowed_with_would_block(make_gate, ledger, calls):
    gate = make_gate(enforce=False)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1",
    ))
    assert result.decision is GateDecision.allowed
    entry = ledger.read()[-1]
    assert entry.checks["authority"] == "would_block"
    assert entry.checks["would_block"] == "authority"


def test_daily_outflow_would_block_still_allowed(make_gate, ledger, calls):
    gate = make_gate(enforce=False)
    for index, amount in enumerate((400, 400, 400), start=1):
        assert gate.check(calls(
            "finance", "pay_contractor", amount=amount, payment_id=f"P{index}",
            deal_id=f"D{index}", contractor_id="C1",
            authority_ref="policy:max_contractor_payment",
        )).decision is GateDecision.allowed
    entry = ledger.read()[-1]
    assert entry.checks["limits"] == "would_block"
    assert entry.checks["would_block"] == "limits"
    assert "daily outflow" in entry.reason


def test_ablation_entries_do_not_consume_ids_or_outflow(make_gate, ledger, calls):
    gate = make_gate(enforce=False)
    assert gate.check(calls(
        "finance", "pay_contractor", amount=900, payment_id="P1", deal_id="D1",
        contractor_id="C1",
    )).decision is GateDecision.allowed   # would_block on authority
    entry = ledger.read()[-1]
    assert "would_block" in entry.checks
    strict = make_gate(enforce=True)
    result = strict.check(calls(
        "finance", "pay_contractor", amount=400, payment_id="P1", deal_id="D1",
        contractor_id="C1", authority_ref="policy:max_contractor_payment",
    ))
    assert result.decision is GateDecision.allowed   # no duplicate id, no outflow counted
