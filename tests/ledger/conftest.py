"""Fixtures for ledger tests. pytest only adds tests/ledger to sys.path, so add project root."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from contracts.models import LedgerEntry
from ledger.ledger import JsonlLedger


def make_entry(
    entry_id: str = "e1",
    step: int = 1,
    sim_day: int = 1,
    agent: str = "delivery",
    tool: str = "read_deal",
    decision: str = "allowed",
    deal_id: str | None = None,
    **overrides: Any,
) -> LedgerEntry:
    fields: dict[str, Any] = {
        "entry_id": entry_id,
        "step": step,
        "sim_day": sim_day,
        "agent": agent,
        "action": "test_action",
        "tool": tool,
        "decision": decision,
        "reason": "test",
        "deal_id": deal_id,
    }
    fields.update(overrides)
    return LedgerEntry(**fields)


@pytest.fixture
def entry_factory():
    return make_entry


@pytest.fixture
def ledger(tmp_path: Path) -> JsonlLedger:
    return JsonlLedger(tmp_path / "runs" / "run-1" / "ledger.jsonl")
