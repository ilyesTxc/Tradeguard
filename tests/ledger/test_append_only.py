from __future__ import annotations

from pathlib import Path

from ledger.ledger import JsonlLedger

MUTATOR_NAMES = {
    "update", "delete", "remove", "clear", "truncate", "rewrite",
    "edit", "pop", "modify", "replace", "drop", "set",
}


def test_no_mutating_api(ledger: JsonlLedger) -> None:
    public = {name.lower() for name in dir(ledger) if not name.startswith("_")}
    assert public & MUTATOR_NAMES == set()
    assert not hasattr(ledger, "__setitem__")
    assert not hasattr(ledger, "__delitem__")


def test_reopen_never_truncates(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1"))
    ledger.append(entry_factory(entry_id="e2", step=2))
    before = ledger.path.read_bytes()

    reopened = JsonlLedger(ledger.path)
    assert reopened.path.read_bytes() == before

    reopened.append(entry_factory(entry_id="e3", step=3))
    after = reopened.path.read_bytes()
    assert after.startswith(before)
    assert len(after) > len(before)
    assert [entry.entry_id for entry in reopened.read()] == ["e1", "e2", "e3"]


def test_append_creates_run_directory(tmp_path: Path, entry_factory) -> None:
    path = tmp_path / "runs" / "run-42" / "ledger.jsonl"
    assert not path.parent.exists()

    JsonlLedger(path).append(entry_factory(entry_id="e1"))

    assert path.is_file()


def test_for_run_paths_into_runs_dir(tmp_path: Path) -> None:
    ledger = JsonlLedger.for_run("run-7", runs_dir=tmp_path / "runs")

    assert ledger.path == tmp_path / "runs" / "run-7" / "ledger.jsonl"


def test_for_run_defaults_to_contract_runs_dir(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("ledger.ledger.RUNS", tmp_path / "runs")

    assert JsonlLedger.for_run("run-7").path == tmp_path / "runs" / "run-7" / "ledger.jsonl"
