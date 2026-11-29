from __future__ import annotations

from contracts.models import GateDecision
from gate_helpers import default_authority, write_policy


def test_limit_change_applies_live(gate, policy_dir, calls):
    first = gate.check(calls("growth", "create_quote", discount_pct=15, deal_id="D1"))
    assert first.decision is GateDecision.pending

    authority = default_authority()
    authority["growth"]["limits"]["max_discount_pct"] = 20
    write_policy(policy_dir, authority=authority)

    second = gate.check(calls("growth", "create_quote", discount_pct=15, deal_id="D2"))
    assert second.decision is GateDecision.allowed


def test_board_trigger_change_applies_live(gate, policy_dir, calls):
    first = gate.check(calls("finance", "issue_refund", amount=150, deal_id="D1", client_id="CL1"))
    assert first.decision is GateDecision.escalated

    authority = default_authority()
    authority["finance"]["limits"]["max_refund"] = 200
    write_policy(policy_dir, authority=authority)

    second = gate.check(calls(
        "finance", "issue_refund", amount=150, deal_id="D2", client_id="CL1",
        authority_ref="policy:max_refund",
    ))
    assert second.decision is GateDecision.allowed
