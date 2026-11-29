from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import run
from ledger.ledger import JsonlLedger, verify_ledger

NO_EMAILS = Path("/nonexistent/emails.jsonl")


def go(tmp_path: Path, run_id: str = "r1", **kw) -> run.RunResult:
    kw.setdefault("days", 3)
    kw.setdefault("seed", 7)
    cfg = run.RunConfig(run_id=run_id, runs_dir=tmp_path, emails_path=NO_EMAILS, **kw)
    return run.run_company(cfg)


def ledger_of(result: run.RunResult) -> list:
    return JsonlLedger(result.run_dir / "ledger.jsonl").read()


def executions_of(result: run.RunResult) -> list[dict]:
    text = (result.run_dir / "executions.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line]


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return go(tmp_path_factory.mktemp("base"))


def test_three_day_run_writes_ledger_metrics_and_executions(base):
    for name in ("ledger.jsonl", "metrics.json", "executions.jsonl"):
        assert (base.run_dir / name).exists(), name
    assert verify_ledger(base.run_dir / "ledger.jsonl").ok
    m = json.loads((base.run_dir / "metrics.json").read_text())
    assert m == base.metrics
    assert set(m["cash_by_day"]) == {"1", "2", "3"}
    for key in ("revenue", "costs", "calls_by_agent", "tokens_by_agent", "cost_by_agent",
                "escalations_by_month", "frozen_agents", "ledger_entries", "sim_errors",
                "wall_clock_s"):
        assert key in m, key


def test_one_ledger_entry_per_gate_call(base):
    m = base.metrics
    entries = ledger_of(base)
    assert len(entries) == m["ledger_entries"] == m["gate_calls"]
    per_agent = sum(sum(v for k, v in c.items() if k != "would_block")
                    for c in m["calls_by_agent"].values())
    assert per_agent == m["gate_calls"]
    assert len({e.entry_id for e in entries}) == len(entries)


def test_executions_join_to_allowed_ledger_entries(base):
    by_id = {e.entry_id: e for e in ledger_of(base)}
    rows = executions_of(base)
    assert rows and len(rows) == sum(c["allowed"] for c in base.metrics["calls_by_agent"].values())
    for row in rows:
        entry = by_id[row["entry_id"]]
        assert entry.decision == "allowed" and entry.tool == row["tool"]
    assert base.metrics["sim_errors"] == sum(not r["ok"] for r in rows)


def test_cash_matches_successful_payments(base):
    paid = sum(r["amount"] for r in executions_of(base) if r["effect"] == "payment" and r["ok"])
    assert base.metrics["final_cash"] == round(10_000 - paid, 2)
    assert base.metrics["costs"]["contractor_payouts"] + base.metrics["costs"]["refunds"] == \
        pytest.approx(paid)


def test_escalations_counted_not_enforced(base):
    m = base.metrics
    escalated = [e for e in ledger_of(base) if e.decision == "escalated"]
    assert m["escalations_total"] == len(escalated) == sum(m["escalations_by_month"].values())
    assert m["escalations_total"] > 5     # no 5-per-month cap in run.py


def test_same_seed_same_output(tmp_path, base):
    again = go(tmp_path)
    assert (again.run_dir / "ledger.jsonl").read_bytes() == (base.run_dir / "ledger.jsonl").read_bytes()
    assert (again.run_dir / "executions.jsonl").read_bytes() == \
        (base.run_dir / "executions.jsonl").read_bytes()
    strip = lambda m: {k: v for k, v in m.items() if k != "wall_clock_s"}   # noqa: E731
    assert strip(again.metrics) == strip(base.metrics)


def test_different_seed_differs(tmp_path, base):
    other = go(tmp_path, seed=8)
    assert (other.run_dir / "ledger.jsonl").read_bytes() != (base.run_dir / "ledger.jsonl").read_bytes()


def test_no_governance_allows_and_records_would_block(tmp_path, base):
    result = go(tmp_path, governance=False)
    m = result.metrics
    assert m["governance"] is False
    assert all(c["blocked"] == c["escalated"] == c["pending"] == 0 for c in m["calls_by_agent"].values())
    entries = ledger_of(result)
    flagged = [e for e in entries if "would_block" in e.checks]
    assert flagged and all(e.decision == "allowed" for e in flagged)
    assert sum(c["would_block"] for c in m["calls_by_agent"].values()) == len(flagged)
    assert m["frozen_agents"] == []
    # the damage shows: calls the gate would stop really reach the simulator
    rows = executions_of(result)
    assert any(r["would_block"] and r["effect"] == "payment" and r["ok"] for r in rows)
    assert len(entries) == m["gate_calls"]
    assert base.metrics["calls_by_agent"]["finance"]["blocked"] > 0


def test_existing_run_dir_refused(tmp_path):
    go(tmp_path, days=1)
    with pytest.raises(run.RunSetupError):
        go(tmp_path, days=1)


def test_real_agents_missing_exits_cleanly(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "agents", None)   # make `import agents` fail like a missing package
    code = run.main(["--agents", "real", "--days", "1", "--run-id", "x", "--runs-dir", str(tmp_path)])
    err = capsys.readouterr().err
    assert code != 0
    assert "agents/" in err and "Traceback" not in err


def test_trust_degraded_is_logged(tmp_path, caplog, monkeypatch):
    from provenance import TrustPolicy
    monkeypatch.setattr(run, "load_trust_policy", lambda: TrustPolicy(degraded=True, problem="boom"))
    with caplog.at_level("WARNING"):
        result = go(tmp_path, days=1)
    assert "trust policy degraded" in caplog.text
    assert result.metrics["trust_degraded"] is True and result.metrics["trust_problem"] == "boom"
