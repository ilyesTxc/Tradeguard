from __future__ import annotations

import pytest

from ledger.ledger import JsonlLedger


@pytest.fixture
def seeded(ledger: JsonlLedger, entry_factory) -> JsonlLedger:
    ledger.append(entry_factory(entry_id="e1", step=1, sim_day=1, agent="growth", tool="read_inbox"))
    ledger.append(entry_factory(entry_id="e2", step=2, sim_day=1, agent="delivery", deal_id="d1"))
    ledger.append(
        entry_factory(
            entry_id="e3", step=3, sim_day=2, agent="delivery", tool="send_email",
            decision="blocked", deal_id="d1",
        )
    )
    ledger.append(
        entry_factory(
            entry_id="e4", step=4, sim_day=2, agent="finance", tool="issue_invoice",
            decision="allowed", deal_id="d2",
        )
    )
    return ledger


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({}, ["e1", "e2", "e3", "e4"]),
        ({"agent": "delivery"}, ["e2", "e3"]),
        ({"sim_day": 2}, ["e3", "e4"]),
        ({"deal_id": "d1"}, ["e2", "e3"]),
        ({"decision": "blocked"}, ["e3"]),
        ({"tool": "read_inbox"}, ["e1"]),
        ({"agent": "delivery", "sim_day": 1}, ["e2"]),
        ({"agent": "growth", "decision": "blocked"}, []),
    ],
)
def test_read_filters(seeded: JsonlLedger, filters: dict, expected: list[str]) -> None:
    assert [entry.entry_id for entry in seeded.read(**filters)] == expected


def test_unknown_filter_is_rejected(seeded: JsonlLedger) -> None:
    with pytest.raises(TypeError):
        seeded.read(agents="delivery")
