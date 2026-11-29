from __future__ import annotations

from contracts.paths import POLICY
from gate import load_gate_policy, policy_rule_exists


def test_repo_policy_loads():
    policy = load_gate_policy(POLICY)
    assert "board" in policy.agents
    assert {"board_approve", "board_deny", "board_freeze", "board_unfreeze"} <= (
        policy.agents["board"].tools
    )
    assert "read_inbox" not in policy.side_effecting_tools
    assert "read_deal" not in policy.side_effecting_tools
    assert "crm_read" not in policy.side_effecting_tools
    assert "ledger_read" not in policy.side_effecting_tools
    assert "pay_contractor" in policy.side_effecting_tools
    assert "send_email" in policy.side_effecting_tools
    assert "freeze_spending" in policy.side_effecting_tools
    assert policy.board_triggers.thresholds["refund_over"] == 100
    assert policy.board_triggers.thresholds["contractor_payment_over"] == 500


def test_policy_rule_lookup():
    assert policy_rule_exists(POLICY, "max_refund")
    assert policy_rule_exists(POLICY, "release_held_deal")
    assert not policy_rule_exists(POLICY, "no_such_rule")
