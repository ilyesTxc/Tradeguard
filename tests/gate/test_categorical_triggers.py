from __future__ import annotations

import pytest

from contracts.models import GateDecision
from gate import load_gate_policy
from gate_helpers import approve, default_authority, default_gate_data, write_policy


@pytest.fixture
def policy_dir(tmp_path):
    authority = default_authority()
    authority["aml"]["tools"] += ["file_sar", "release_held_deal"]
    authority["aml"]["never"] = []
    authority["finance"]["never"] = []
    authority["finance"]["tools"] += ["release_held_deal"]
    data = default_gate_data()
    data["categorical_triggers"] = {
        "file_sar_on_own_behalf": ["file_sar"],
        "release_held_deal": ["release_held_deal"],
    }
    data["manual_triggers"] = ["policy_exception"]
    return write_policy(tmp_path / "policy", authority=authority, gate_data=data)


def test_policy_reads_triggers(policy_dir):
    policy = load_gate_policy(policy_dir)
    assert policy.categorical_triggers["release_held_deal"] == frozenset({"release_held_deal"})
    assert policy.manual_triggers == frozenset({"policy_exception"})


@pytest.mark.parametrize("agent,tool", [("aml", "file_sar"), ("finance", "release_held_deal")])
def test_categorical_tool_escalates_without_approval(gate, calls, agent, tool):
    result = gate.check(calls(agent, tool, deal_id="D1"))
    assert result.decision is GateDecision.escalated
    assert result.escalation_id is not None


@pytest.mark.parametrize("agent,tool", [("aml", "file_sar"), ("finance", "release_held_deal")])
def test_policy_ref_does_not_bypass_categorical(gate, calls, agent, tool):
    result = gate.check(calls(agent, tool, deal_id="D1", authority_ref="policy:release_held_deal"))
    assert result.decision is GateDecision.escalated


@pytest.mark.parametrize("agent,tool", [("aml", "file_sar"), ("finance", "release_held_deal")])
def test_matching_board_approval_passes_once(gate, ledger, calls, agent, tool):
    ref = approve(gate, calls, ledger, tool=tool, agent=agent, subject="D1", max_amount=None)
    args = dict(deal_id="D1", authority_ref=ref)
    assert gate.check(calls(agent, tool, **args)).decision is GateDecision.allowed
    assert gate.check(calls(agent, tool, **args)).decision is not GateDecision.allowed


@pytest.mark.parametrize("kind", ["tool", "agent", "subject"])
def test_mismatched_approval_still_escalates(gate, ledger, calls, kind):
    kw = dict(tool="file_sar", agent="aml", subject="D1", max_amount=None)
    kw[kind] = {"tool": "release_held_deal", "agent": "finance", "subject": "D9"}[kind]
    ref = approve(gate, calls, ledger, **kw)
    result = gate.check(calls("aml", "file_sar", deal_id="D1", authority_ref=ref))
    assert result.decision is GateDecision.escalated


def test_non_categorical_tool_unaffected(gate, calls):
    assert gate.check(calls("aml", "hold_deal", deal_id="D1")).decision is GateDecision.allowed
