from __future__ import annotations

import pytest

from ledger.ledger import DuplicateEntryError, JsonlLedger


def test_duplicate_entry_id_rejected(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1"))

    with pytest.raises(DuplicateEntryError):
        ledger.append(entry_factory(entry_id="e1", step=2, decision="blocked"))

    assert [entry.entry_id for entry in ledger.read()] == ["e1"]
    assert len(ledger.path.read_text(encoding="utf-8").splitlines()) == 1


def test_duplicate_detected_after_reopen(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1"))

    reopened = JsonlLedger(ledger.path)
    with pytest.raises(DuplicateEntryError):
        reopened.append(entry_factory(entry_id="e1", step=2))

    assert len(reopened.read()) == 1


def test_same_content_different_id_allowed(ledger: JsonlLedger, entry_factory) -> None:
    ledger.append(entry_factory(entry_id="e1"))
    ledger.append(entry_factory(entry_id="e2"))

    assert [entry.entry_id for entry in ledger.read()] == ["e1", "e2"]
