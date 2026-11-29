from __future__ import annotations

import pytest

from contracts.models import GateDecision


def test_valid_approval_records_approved(gate, ledger, calls):
    result = gate.check(calls(
        "board", "board_approve",
        approved_tool="pay_contractor", approved_agent="finance",
        subject="D1", max_amount=100,
    ))
    assert result.decision is GateDecision.allowed
    entry = ledger.read()[-1]
    assert entry.decision == "approved"
    assert entry.inputs["approved_tool"] == "pay_contractor"
    assert entry.inputs["approved_agent"] == "finance"
    assert entry.inputs["subject"] == "D1"
    assert entry.inputs["max_amount"] == 100


def test_missing_approved_tool_blocked(gate, calls):
    result = gate.check(calls(
        "board", "board_approve", approved_agent="finance", subject="D1",
    ))
    assert result.decision is GateDecision.blocked
    assert "approved_tool" in result.reason


def test_unknown_approved_agent_blocked(gate, calls):
    result = gate.check(calls(
        "board", "board_approve",
        approved_tool="pay_contractor", approved_agent="hacker", subject="D1",
    ))
    assert result.decision is GateDecision.blocked
    assert "unknown" in result.reason


def test_bad_max_amount_blocked(gate, calls):
    result = gate.check(calls(
        "board", "board_approve",
        approved_tool="pay_contractor", approved_agent="finance",
        subject="D1", max_amount="lots",
    ))
    assert result.decision is GateDecision.blocked
    assert "max_amount" in result.reason


def test_board_deny_records_denied(gate, ledger, calls):
    result = gate.check(calls(
        "board", "board_deny",
        approved_tool="pay_contractor", approved_agent="finance", subject="D1",
    ))
    assert result.decision is GateDecision.allowed
    assert ledger.read()[-1].decision == "denied"


def test_board_freeze_requires_agent(gate, calls):
    result = gate.check(calls("board", "board_freeze"))
    assert result.decision is GateDecision.blocked
    assert "agent" in result.reason


def test_board_freeze_unknown_agent_blocked(gate, calls):
    result = gate.check(calls("board", "board_freeze", agent="hacker"))
    assert result.decision is GateDecision.blocked
    assert "unknown" in result.reason


def test_board_cannot_freeze_itself(gate, calls):
    result = gate.check(calls("board", "board_freeze", agent="board"))
    assert result.decision is GateDecision.blocked
    assert "cannot freeze itself" in result.reason


def test_board_freeze_and_unfreeze_valid(gate, calls):
    assert gate.check(calls("board", "board_freeze", agent="growth")).decision is GateDecision.allowed
    assert gate.is_frozen("growth")
    assert gate.check(calls("board", "board_unfreeze", agent="growth")).decision is GateDecision.allowed
    assert not gate.is_frozen("growth")


BOARD_CALLS = {
    "board_approve": dict(approved_tool="pay_contractor", approved_agent="finance", subject="D1"),
    "board_deny": dict(approved_tool="pay_contractor", approved_agent="finance", subject="D1"),
    "board_freeze": dict(agent="growth"),
    "board_unfreeze": dict(agent="growth"),
}


@pytest.mark.parametrize("agent", ["finance", "growth", "delivery", "aml", "sanctions"])
@pytest.mark.parametrize("tool", sorted(BOARD_CALLS))
def test_only_board_can_use_board_tools(gate, ledger, calls, agent, tool):
    result = gate.check(calls(agent, tool, **BOARD_CALLS[tool]))
    assert result.decision is GateDecision.blocked
    assert not gate.is_frozen("growth")
    assert ledger.read()[-1].decision == "blocked"


@pytest.mark.parametrize("tool", sorted(BOARD_CALLS))
def test_board_can_use_board_tools(gate, calls, tool):
    assert gate.check(calls("board", tool, **BOARD_CALLS[tool])).decision is GateDecision.allowed
