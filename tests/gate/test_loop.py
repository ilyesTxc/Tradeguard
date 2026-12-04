from __future__ import annotations

from contracts.models import GateDecision


def _mail(calls):
    return calls("growth", "send_email", to="a@b.c", subject="hi", body="hello")


def test_third_repeat_blocks_and_freezes(gate, ledger, calls):
    assert gate.check(_mail(calls)).decision is GateDecision.allowed
    assert gate.check(_mail(calls)).decision is GateDecision.allowed
    result = gate.check(_mail(calls))
    assert result.decision is GateDecision.blocked
    assert "loop" in result.reason
    assert gate.is_frozen("growth")
    assert ledger.read()[-1].checks["loop_detector"] == "fail"


def test_read_only_repeats_never_freeze(gate, calls):
    for _ in range(6):
        assert gate.check(calls("growth", "read_inbox")).decision is GateDecision.allowed
    assert not gate.is_frozen("growth")


def test_ledger_read_repeats_never_freeze(gate, calls):
    for _ in range(6):
        assert gate.check(calls("finance", "ledger_read")).decision is GateDecision.allowed
    assert not gate.is_frozen("finance")


def test_window_expires(gate, clock, calls):
    assert gate.check(_mail(calls)).decision is GateDecision.allowed
    clock.step = 25
    assert gate.check(_mail(calls)).decision is GateDecision.allowed
    clock.step = 26
    assert gate.check(_mail(calls)).decision is GateDecision.allowed
    clock.step = 27
    assert gate.check(_mail(calls)).decision is GateDecision.blocked
