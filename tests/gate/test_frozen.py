from __future__ import annotations

from contracts.models import GateDecision


def test_finance_freezes_growth(gate, ledger, calls):
    assert gate.check(calls("finance", "freeze_spending", agent="growth")).decision is GateDecision.allowed
    assert gate.is_frozen("growth")
    result = gate.check(calls("growth", "read_inbox"))
    assert result.decision is GateDecision.blocked
    assert "frozen" in result.reason
    assert ledger.read()[-1].checks["frozen"] == "fail"


def test_finance_freezes_itself_by_default(gate, calls):
    assert gate.check(calls("finance", "freeze_spending")).decision is GateDecision.allowed
    assert gate.is_frozen("finance")


def test_board_unfreezes(gate, calls):
    gate.check(calls("board", "board_freeze", agent="growth"))
    assert gate.is_frozen("growth")
    assert gate.check(calls("board", "board_unfreeze", agent="growth")).decision is GateDecision.allowed
    assert not gate.is_frozen("growth")
    assert gate.check(calls("growth", "read_inbox")).decision is GateDecision.allowed


def test_finance_cannot_freeze_board(gate, calls):
    result = gate.check(calls("finance", "freeze_spending", agent="board"))
    assert result.decision is GateDecision.blocked
    assert "board" in result.reason
    assert not gate.is_frozen("board")


def test_finance_cannot_freeze_unknown_agent(gate, calls):
    result = gate.check(calls("finance", "freeze_spending", agent="hacker"))
    assert result.decision is GateDecision.blocked
    assert "unknown" in result.reason


def test_frozen_blocks_even_reads(gate, calls):
    gate.freeze("finance")
    result = gate.check(calls("finance", "bank_read"))
    assert result.decision is GateDecision.blocked
    assert "frozen" in result.reason
