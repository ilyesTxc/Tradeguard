import json
from pathlib import Path

from contracts.models import LedgerEntry
from dashboard.fakes import make_fake_ledger


def test_fake_ledger_contract_and_determinism(tmp_path: Path):
    a = make_fake_ledger(7, 5, tmp_path / "a")
    b = make_fake_ledger(7, 5, tmp_path / "b")
    ledger_a = (a / "ledger.jsonl").read_bytes()
    ledger_b = (b / "ledger.jsonl").read_bytes()
    assert ledger_a == ledger_b
    entries = [LedgerEntry.model_validate_json(line) for line in ledger_a.decode().splitlines() if line.strip()]
    assert entries
    assert {e.action for e in entries} >= {"deal.received", "rules.evaluated", "decision.made"}
    assert all(e.cost_usd <= 0.05 for e in entries)
    metrics = json.loads((a / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["days"] == 5
    assert metrics["board_budget"] == 5
