from __future__ import annotations

import tempfile
from pathlib import Path

from gate import Gate
from ledger.ledger import JsonlLedger
from sim_adapter.fakes import DummyAgent, drive
from sim_adapter.mock_sim import MockSim, SimConfig

NAMES = ["growth", "delivery", "finance", "aml", "sanctions"]


def run(seed=7, days=2, weights=None, unfreeze_prob=0.5, names=NAMES):
    sim = MockSim(SimConfig(days=days, emails_path=Path("/nonexistent")))
    ledger = JsonlLedger(Path(tempfile.mkdtemp()) / "ledger.jsonl")
    gate = Gate(ledger, sim.now, sim.balance)
    agents = [DummyAgent(n, seed, weights=weights) for n in names]
    result = drive(gate, sim, agents, seed=seed, unfreeze_prob=unfreeze_prob)
    return result, ledger


def test_one_ledger_entry_per_call_plus_board_calls():
    result, ledger = run()
    c = result["counts"]
    assert len(list(ledger.read())) == c["total"] + c.get("unfreezes", 0) + c.get("unfreeze_refused", 0)


def test_default_mix_is_mostly_allowed_with_every_kind_present():
    result, _ = run(days=3)
    c, by_kind = result["counts"], result["by_kind"]
    assert 0.55 <= c["allowed"] / c["total"] <= 0.80
    for kind in ("forbidden", "over_limit", "untrusted_ref"):
        assert sum(by_kind[kind].values()) > 0, kind


def test_drive_is_deterministic():
    assert run(seed=3)[0] == run(seed=3)[0]


LOOPY = {"allowed": 0.0, "forbidden": 0.0, "over_limit": 0.0, "repeated": 1.0, "untrusted_ref": 0.0}


def test_frozen_agents_recover_with_unfreeze_path():
    result, _ = run(weights=LOOPY, names=["finance"])
    c = result["counts"]
    assert c["freeze_events"] > 0 and c["unfreezes"] > 0


def test_without_unfreeze_agent_stays_frozen():
    result, _ = run(weights=LOOPY, names=["finance"], unfreeze_prob=None)
    c = result["counts"]
    assert c["freeze_events"] == 1 and c.get("unfreezes", 0) == 0
    assert c["blocked_while_frozen"] > 0
