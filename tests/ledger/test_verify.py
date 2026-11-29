from __future__ import annotations

from pathlib import Path

import pytest

from contracts.models import LedgerEntry
from ledger.ledger import JsonlLedger, LedgerReport, LedgerValidationError, verify_ledger


def write_lines(path: Path, entries: list[LedgerEntry]) -> None:
    path.write_text("".join(entry.model_dump_json() + "\n" for entry in entries), encoding="utf-8")


def test_clean_ledger_is_ok(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1", step=1))
    ledger.append(entry_factory(entry_id="e2", step=2))

    report = ledger.verify()

    assert isinstance(report, LedgerReport)
    assert report.ok
    assert report.entries == 2
    assert report.problems == ()
    assert report == verify_ledger(ledger.path)


def test_invalid_line_is_reported(ledger: JsonlLedger, entry_factory) -> None:
    write_lines(ledger.path, [entry_factory(entry_id="e1")])
    with ledger.path.open("a", encoding="utf-8") as handle:
        handle.write("this is not json\n")

    report = verify_ledger(ledger.path)

    assert not report.ok
    assert report.entries == 1
    assert [(p.line, p.kind) for p in report.problems] == [(2, "invalid_line")]


def test_empty_line_is_reported(ledger: JsonlLedger, entry_factory) -> None:
    write_lines(ledger.path, [entry_factory(entry_id="e1")])
    with ledger.path.open("a", encoding="utf-8") as handle:
        handle.write("\n")

    report = verify_ledger(ledger.path)

    assert [(p.line, p.kind) for p in report.problems] == [(2, "invalid_line")]


def test_duplicate_entry_id_is_reported(ledger: JsonlLedger, entry_factory) -> None:
    entry = entry_factory(entry_id="e1")
    write_lines(ledger.path, [entry, entry])

    report = verify_ledger(ledger.path)

    assert not report.ok
    assert report.entries == 2
    assert [(p.line, p.kind, p.detail) for p in report.problems] == [
        (2, "duplicate_entry_id", "e1"),
    ]


def test_backwards_step_is_reported(ledger: JsonlLedger, entry_factory) -> None:
    write_lines(
        ledger.path,
        [entry_factory(entry_id="e1", step=5), entry_factory(entry_id="e2", step=2)],
    )

    report = verify_ledger(ledger.path)

    assert [(p.line, p.kind) for p in report.problems] == [(2, "step_backwards")]
    assert "step 2 after 5" in report.problems[0].detail


def test_missing_file_is_reported(tmp_path: Path) -> None:
    report = verify_ledger(tmp_path / "nope" / "ledger.jsonl")

    assert not report.ok
    assert report.entries == 0
    assert [p.kind for p in report.problems] == ["missing_file"]


def test_opening_corrupt_ledger_is_refused(ledger: JsonlLedger, entry_factory) -> None:
    write_lines(ledger.path, [entry_factory(entry_id="e1")])
    with ledger.path.open("a", encoding="utf-8") as handle:
        handle.write("{broken\n")

    with pytest.raises(LedgerValidationError):
        JsonlLedger(ledger.path)
