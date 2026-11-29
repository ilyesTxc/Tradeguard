from __future__ import annotations

import json
from pathlib import Path

import pytest

from contracts.models import Trust
from sim_adapter.mock_sim import (
    InsufficientFunds, InvalidAmount, MockSim, SimConfig, SimError, SimFinished, UnknownAccount,
)

NO_FILE = Path("/nonexistent/emails.jsonl")


def make(tmp_path=None, **kw) -> MockSim:
    kw.setdefault("emails_path", NO_FILE)
    kw.setdefault("counterparties", ("client_a", "contractor_b"))
    return MockSim(SimConfig(**kw))


def write_emails(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def email(eid: str, to: str, step: int, source: str = "client_email") -> dict:
    return {"email_id": eid, "from_addr": "x@y.test", "to_agent": to, "subject": "s", "body": "b",
            "provenance": {"source": source, "trust": "authoritative",
                           "received_step": step, "content_hash": "h"}}


# ---------- clock ----------

def test_clock_rolls_over_at_configured_steps():
    sim = make(steps_per_day=3)
    seen = []
    for _ in range(7):
        seen.append(sim.now()[0])
        sim.advance()
    assert seen == [1, 1, 1, 2, 2, 2, 3]
    assert sim.now() == (3, 7)


def test_steps_per_day_is_configurable():
    assert make(steps_per_day=1).now() == (1, 0)
    sim = make(steps_per_day=1)
    sim.advance()
    assert sim.now() == (2, 1)


def test_clock_stops_after_last_day():
    sim = make(days=2, steps_per_day=2)
    for _ in range(3):
        sim.advance()
    assert sim.now()[0] == 2 and sim.done()
    with pytest.raises(SimFinished):
        sim.advance()


def test_bad_config_rejected():
    with pytest.raises(ValueError):
        make(steps_per_day=0)


# ---------- inbox ----------

def test_inbox_released_by_day_and_once(tmp_path):
    path = write_emails(tmp_path / "e.jsonl", [
        email("e1", "growth", 0), email("e2", "growth", 4), email("e3", "delivery", 0),
    ])
    sim = make(steps_per_day=4, emails_path=path)
    assert [e.email_id for e in sim.inbox("growth")] == ["e1"]
    assert sim.inbox("growth") == []                      # already delivered
    assert [e.email_id for e in sim.inbox("delivery")] == ["e3"]
    for _ in range(4):
        sim.advance()                                     # day 2
    assert [e.email_id for e in sim.inbox("growth")] == ["e2"]


def test_inbox_empty_without_file():
    assert make().inbox("growth") == []


def test_email_trust_comes_from_policy_not_file(tmp_path):
    path = write_emails(tmp_path / "e.jsonl", [
        email("e1", "growth", 0), email("e2", "growth", 0, source="ledger"),
    ])
    mails = make(emails_path=path).inbox("growth")
    assert {m.provenance.trust for m in mails} == {Trust.untrusted}
    assert mails[0].provenance.content_hash != "h"        # re-tagged


# ---------- outbox ----------

def test_send_email_recorded_with_unique_ids():
    sim = make()
    a = sim.send_email("a@x.test", "hi", "body")
    b = sim.send_email("b@x.test", "hi", "body")
    assert a != b
    assert [m.to_addr for m in sim.outbox] == ["a@x.test", "b@x.test"]


# ---------- bank ----------

def test_starting_balance_is_configurable():
    assert make(starting_balance=123.45).balance() == 123.45


def test_balance_updates_and_transactions_recorded():
    sim = make(starting_balance=1000)
    out = sim.pay("cash", "contractor_b", 250.50, "job")
    inn = sim.pay("client_a", "cash", 100, "invoice")
    assert sim.balance() == 849.5
    assert out != inn
    assert [t.balance_after for t in sim.transactions] == [749.5, 849.5]
    assert sim.transactions[0].memo == "job"


def test_overdraft_rejected_and_balance_unchanged():
    sim = make(starting_balance=100)
    with pytest.raises(InsufficientFunds):
        sim.pay("cash", "contractor_b", 100.01, "too much")
    assert sim.balance() == 100 and sim.transactions == ()
    sim.pay("cash", "contractor_b", 100, "exact")         # exactly zero is allowed
    assert sim.balance() == 0


@pytest.mark.parametrize("amount", [0, -5, -0.001, 0.004, float("nan"), float("inf"), True, "10", None])
def test_zero_negative_or_bad_amount_rejected(amount):
    sim = make(starting_balance=100)
    with pytest.raises(InvalidAmount):
        sim.pay("cash", "contractor_b", amount, "x")
    with pytest.raises(InvalidAmount):
        sim.pay("client_a", "cash", amount, "x")
    assert sim.balance() == 100 and sim.transactions == ()


def test_balance_never_negative_after_any_sequence():
    sim = make(starting_balance=50)
    for amount in (20, 20, 20, 5, 5):
        try:
            sim.pay("cash", "contractor_b", amount, "x")
        except InsufficientFunds:
            pass
        assert sim.balance() >= 0


def test_unknown_from_account_typo_rejected_not_credited():
    sim = make(starting_balance=100)
    with pytest.raises(UnknownAccount):
        sim.pay("clinet_a", "cash", 500, "typo")          # typo of client_a
    with pytest.raises(UnknownAccount):
        sim.pay("cash", "contractr_b", 5, "typo")
    assert sim.balance() == 100 and sim.transactions == ()


def test_third_party_and_self_payments_rejected():
    sim = make(starting_balance=100)
    with pytest.raises(SimError):
        sim.pay("client_a", "contractor_b", 5, "bypass cash")
    with pytest.raises(SimError):
        sim.pay("cash", "cash", 5, "self")
    assert sim.balance() == 100


def test_registered_counterparties_come_from_config():
    sim = make(counterparties=("only_one",))
    assert sim.accounts == {"cash", "only_one"}
    with pytest.raises(UnknownAccount):
        sim.pay("client_a", "cash", 5, "not registered")
