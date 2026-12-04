from __future__ import annotations

import json

import pytest

from contracts.models import LedgerEntry
from ledger.ledger import JsonlLedger, LedgerValidationError


def test_append_then_read_roundtrip(ledger: JsonlLedger, entry_factory) -> None:
    first = entry_factory(entry_id="e1", step=1, sim_day=1)
    second = entry_factory(entry_id="e2", step=2, sim_day=1, tool="send_email", decision="blocked")

    ledger.append(first)
    ledger.append(second)

    entries = ledger.read()
    assert entries == [first, second]
    assert all(isinstance(entry, LedgerEntry) for entry in entries)
    assert len(ledger) == 2


def test_one_line_per_entry_and_flushed(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1"))
    ledger.append(entry_factory(entry_id="e2", step=2))

    raw = ledger.path.read_text(encoding="utf-8")  # no close() call: content must already be on disk
    lines = raw.splitlines()
    assert len(lines) == 2
    assert raw.endswith("\n")
    assert [json.loads(line)["entry_id"] for line in lines] == ["e1", "e2"]


def test_read_sees_append_from_another_instance(ledger: JsonlLedger, entry_factory) -> None:
    other = JsonlLedger(ledger.path)
    other.append(entry_factory(entry_id="e9"))

    assert [entry.entry_id for entry in ledger.read()] == ["e9"]


def test_append_rejects_mutated_invalid_entry(ledger: JsonlLedger, entry_factory) -> None:
    entry = entry_factory(entry_id="e1")
    entry.agent = "intruder"  # type: ignore[assignment]

    with pytest.raises(LedgerValidationError):
        ledger.append(entry)

    assert ledger.read() == []
    assert not ledger.path.exists()


def test_append_rejects_empty_entry_id(ledger: JsonlLedger, entry_factory) -> None:
    with pytest.raises(LedgerValidationError):
        ledger.append(entry_factory(entry_id="   "))

    assert not ledger.path.exists()


def test_append_rejects_non_entry(ledger: JsonlLedger) -> None:
    with pytest.raises(TypeError):
        ledger.append({"entry_id": "e1"})  # type: ignore[arg-type]
