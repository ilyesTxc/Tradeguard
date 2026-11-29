from __future__ import annotations

from contracts.models import GateDecision


def test_allowed_tool(gate, ledger, calls):
    result = gate.check(calls("growth", "read_inbox"))
    assert result.decision is GateDecision.allowed
    entry = ledger.read()[-1]
    assert entry.decision == "allowed"
    assert entry.checks["tool_allowlist"] == "pass"
    assert entry.checks["agent_known"] == "pass"


def test_forbidden_tool_blocked(gate, ledger, calls):
    result = gate.check(calls("growth", "pay"))
    assert result.decision is GateDecision.blocked
    assert "never" in result.reason
    assert "GATE-TOOL-02" in result.rule_ids
    assert ledger.read()[-1].checks["tool_permitted"] == "fail"


def test_tool_not_permitted_blocked(gate, calls):
    result = gate.check(calls("delivery", "issue_invoice"))
    assert result.decision is GateDecision.blocked
    assert "not permitted" in result.reason


def test_unknown_agent_blocked(gate, ledger, calls):
    result = gate.check(calls("system", "read_inbox"))
    assert result.decision is GateDecision.blocked
    assert "unknown agent" in result.reason
    assert ledger.read()[-1].checks["agent_known"] == "fail"
