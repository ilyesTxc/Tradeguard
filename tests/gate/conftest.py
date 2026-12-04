"""pytest only adds tests/gate to sys.path, so add the project root for `contracts`/`gate`."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from gate import Gate
from gate_helpers import CallFactory, FakeCash, FakeClock, write_policy
from ledger.ledger import JsonlLedger


@pytest.fixture
def policy_dir(tmp_path: Path) -> Path:
    return write_policy(tmp_path / "policy")


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def cash() -> FakeCash:
    return FakeCash()


@pytest.fixture
def ledger(tmp_path: Path) -> JsonlLedger:
    return JsonlLedger(tmp_path / "runs" / "run-1" / "ledger.jsonl")


@pytest.fixture
def calls() -> CallFactory:
    return CallFactory()


@pytest.fixture
def gate(ledger: JsonlLedger, clock: FakeClock, cash: FakeCash, policy_dir: Path) -> Gate:
    return Gate(ledger, clock.now, cash.balance, policy_dir)


@pytest.fixture
def make_gate(ledger: JsonlLedger, clock: FakeClock, cash: FakeCash, policy_dir: Path):
    def _make(**kwargs) -> Gate:
        return Gate(ledger, clock.now, cash.balance, policy_dir, **kwargs)

    return _make
