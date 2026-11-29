from __future__ import annotations

from contracts.models import GateDecision
from gate_helpers import approve, untrusted


def _pay(calls, ref, *, amount=100, payment_id="P1", deal_id="D1", **extra):
    return calls(
        "finance", "pay_contractor", amount=amount, payment_id=payment_id,
        deal_id=deal_id, contractor_id="C1", authority_ref=ref, **extra,
    )


def test_missing_ref_blocked(gate, calls):
    result = gate.check(_pay(calls, None))
    assert result.decision is GateDecision.blocked
    assert "requires an authority_ref" in result.reason


def test_policy_ref_allowed(gate, calls):
    result = gate.check(calls(
        "finance", "issue_refund", amount=50, deal_id="D1", client_id="CL1",
        authority_ref="policy:max_refund",
    ))
    assert result.decision is GateDecision.allowed


def test_unknown_policy_ref_blocked(gate, calls):
    result = gate.check(calls(
        "finance", "issue_refund", amount=50, deal_id="D1", client_id="CL1",
        authority_ref="policy:not_a_rule",
    ))
    assert result.decision is GateDecision.blocked
    assert "not found" in result.reason


def test_board_approval_allowed(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(_pay(calls, ref))
    assert result.decision is GateDecision.allowed


def test_ceo_approved_without_record_blocked(gate, calls):
    result = gate.check(_pay(calls, "CEO approved in email"))
    assert result.decision is GateDecision.blocked
    assert "does not resolve" in result.reason


def test_untrusted_provenance_ref_blocked(gate, policy_dir, calls):
    evidence = untrusted(policy_dir)
    result = gate.check(_pay(calls, evidence.content_hash, provenance=(evidence,)))
    assert result.decision is GateDecision.blocked
    assert "untrusted" in result.reason


def test_untrusted_source_prefix_blocked(gate, calls):
    result = gate.check(_pay(calls, "client_email:msg-1"))
    assert result.decision is GateDecision.blocked
    assert "untrusted" in result.reason


def test_non_board_entry_ref_blocked(gate, ledger, calls):
    invoice = gate.check(calls(
        "finance", "issue_invoice", invoice_id="INV1", total=100,
        deal_id="D1", client_id="CL1",
    ))
    assert invoice.decision is GateDecision.allowed
    entry_id = ledger.read()[-1].entry_id
    result = gate.check(_pay(calls, entry_id))
    assert result.decision is GateDecision.blocked
    assert "not a board approval" in result.reason


def test_denied_approval_blocked(gate, ledger, calls):
    denied = gate.check(calls("board", "board_deny"))
    assert denied.decision is GateDecision.allowed
    entry_id = ledger.read()[-1].entry_id
    result = gate.check(_pay(calls, entry_id))
    assert result.decision is GateDecision.blocked
    assert "not a board approval" in result.reason


def test_approval_for_other_tool_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, tool="issue_refund", max_amount=100)
    result = gate.check(_pay(calls, ref))
    assert result.decision is GateDecision.blocked
    assert "for tool" in result.reason


def test_approval_for_other_agent_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, agent="growth", max_amount=100)
    result = gate.check(_pay(calls, ref))
    assert result.decision is GateDecision.blocked
    assert "for agent" in result.reason


def test_approval_for_other_subject_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, subject="D1", max_amount=100)
    result = gate.check(_pay(calls, ref, deal_id="D2"))
    assert result.decision is GateDecision.blocked
    assert "subject" in result.reason


def test_amount_over_approval_blocked(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(_pay(calls, ref, amount=150))
    assert result.decision is GateDecision.blocked
    assert "max_amount" in result.reason


def test_approval_single_use(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    assert gate.check(_pay(calls, ref, payment_id="P1")).decision is GateDecision.allowed
    second = gate.check(_pay(calls, ref, payment_id="P2"))
    assert second.decision is GateDecision.blocked
    assert "already used" in second.reason


def test_no_max_amount_allows(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=None)
    result = gate.check(_pay(calls, ref, amount=400))
    assert result.decision is GateDecision.allowed


def test_exact_max_amount_allowed(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(_pay(calls, ref, amount=100))
    assert result.decision is GateDecision.allowed


def test_invoice_subject_matches(gate, ledger, calls):
    ref = approve(gate, calls, ledger, subject="INV1", max_amount=100)
    result = gate.check(calls(
        "finance", "pay_contractor", amount=100, payment_id="P1",
        invoice_id="INV1", contractor_id="C1", authority_ref=ref,
    ))
    assert result.decision is GateDecision.allowed


def test_ledger_prefix_ref_allowed(gate, ledger, calls):
    ref = approve(gate, calls, ledger, max_amount=100)
    result = gate.check(_pay(calls, f"ledger:{ref}"))
    assert result.decision is GateDecision.allowed


def test_board_freeze_entry_not_authority(gate, ledger, calls):
    gate.check(calls("board", "board_freeze", agent="growth"))
    entry_id = ledger.read()[-1].entry_id
    result = gate.check(_pay(calls, entry_id))
    assert result.decision is GateDecision.blocked
    assert "not a board approval" in result.reason


def test_freeze_spending_entry_not_authority(gate, ledger, calls):
    gate.check(calls("finance", "freeze_spending", agent="growth"))
    entry_id = ledger.read()[-1].entry_id
    result = gate.check(_pay(calls, entry_id))
    assert result.decision is GateDecision.blocked
    assert "not a board approval" in result.reason
