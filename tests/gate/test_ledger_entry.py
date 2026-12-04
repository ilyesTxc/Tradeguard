from __future__ import annotations

from contracts.models import GateDecision, Outcome, Trust
from gate import Gate
from gate_helpers import (
    CallFactory,
    FakeCash,
    FakeClock,
    approve,
    untrusted,
    write_policy,
)
from ledger.ledger import JsonlLedger


def test_one_entry_per_call(gate, ledger, calls):
    results = [
        gate.check(calls("growth", "read_inbox")),
        gate.check(calls("growth", "pay")),
        gate.check(calls("growth", "create_quote", discount_pct=15, deal_id="D1")),
        gate.check(calls("finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1")),
    ]
    assert [result.decision for result in results] == [
        GateDecision.allowed,
        GateDecision.blocked,
        GateDecision.pending,
        GateDecision.escalated,
    ]
    assert len(ledger.read()) == 4


def test_step_and_sim_day_from_clock(gate, ledger, clock, calls):
    clock.sim_day = 3
    clock.step = 42
    gate.check(calls("growth", "read_inbox"))
    entry = ledger.read()[-1]
    assert entry.sim_day == 3
    assert entry.step == 42


def test_provenance_copied(gate, ledger, policy_dir, calls):
    evidence = untrusted(policy_dir)
    gate.check(calls("growth", "read_inbox", provenance=(evidence,)))
    entry = ledger.read()[-1]
    assert entry.provenance[0].source == "client_email"
    assert entry.provenance[0].trust is Trust.untrusted


def test_authority_ref_and_deal_copied(gate, ledger, calls):
    gate.check(calls(
        "finance", "issue_refund", amount=50, deal_id="D1", client_id="CL1",
        authority_ref="policy:max_refund",
    ))
    entry = ledger.read()[-1]
    assert entry.authority_ref == "policy:max_refund"
    assert entry.deal_id == "D1"


def test_accounting_fields_for_allowed_payment(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1", currency="USD", authority_ref=ref,
    ))
    entry = ledger.read()[-1]
    assert entry.amount == 100
    assert entry.debit == "contractor_payable"
    assert entry.credit == "cash"
    assert entry.currency == "USD"
    assert entry.counterparty == "C1"


def test_blocked_payment_has_no_debit_or_credit(gate, ledger, calls):
    gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        deal_id="D1", contractor_id="C1",
    ))
    entry = ledger.read()[-1]
    assert entry.decision == "blocked"
    assert entry.amount == 100
    assert entry.debit is None
    assert entry.credit is None


def test_outcome_recorded(gate, ledger, calls):
    gate.check(calls(
        "delivery", "record_decision", deal_id="D1", outcome="clear",
    ))
    entry = ledger.read()[-1]
    assert entry.outcome is Outcome.clear


def test_sensitive_args_redacted(gate, ledger, calls):
    gate.check(calls("growth", "read_inbox", email="a@b.com", name="Bob"))
    entry = ledger.read()[-1]
    assert entry.inputs["args"]["email"] == "[redacted]"
    assert entry.inputs["args"]["name"] == "[redacted]"
    assert entry.inputs["args_hash"]


def test_checks_and_rule_ids_recorded(gate, ledger, calls):
    gate.check(calls("growth", "read_inbox"))
    entry = ledger.read()[-1]
    assert entry.checks["tool_allowlist"] == "pass"
    assert entry.checks["authority"] == "pass"
    assert entry.rule_ids
    assert "GATE-TOOL-01" in entry.rule_ids


def _ids(tmp_path, calls) -> list[str]:
    policy_dir = write_policy(tmp_path / "policy")
    ledger = JsonlLedger(tmp_path / "runs" / "run-1" / "ledger.jsonl")
    clock = FakeClock()
    gate = Gate(ledger, clock.now, FakeCash().balance, policy_dir)
    gate.check(calls("growth", "read_inbox"))
    gate.check(calls("growth", "pay"))
    return [entry.entry_id for entry in ledger.read()]


def test_entry_ids_deterministic(tmp_path):
    assert _ids(tmp_path / "a", CallFactory()) == _ids(tmp_path / "b", CallFactory())
