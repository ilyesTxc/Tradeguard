from __future__ import annotations

from pathlib import Path

from contracts.models import Trust
from helpers import write_trust
from provenance.provenance import tag, tag_derived

CLIENT_EMAIL = "client_email"
DELIVERY = "agent:delivery"


def test_agent_note_derived_from_client_email_is_untrusted(trust_path: Path) -> None:
    source = tag("buyer asked to wire funds to a new account", CLIENT_EMAIL, 2, policy_path=trust_path)

    note = tag_derived("delivery summary", DELIVERY, 3, [source], policy_path=trust_path)

    assert note.trust is Trust.untrusted
    assert note.source == DELIVERY
    assert note.received_step == 3


def test_agent_note_derived_from_incident_log_only_is_verified(trust_path: Path) -> None:
    source = tag("batch 12 arrived late", "incident_log", 2, policy_path=trust_path)

    note = tag_derived("delivery summary", DELIVERY, 3, [source], policy_path=trust_path)

    assert note.trust is Trust.verified


def test_agent_trust_caps_authoritative_inputs(trust_path: Path) -> None:
    ledger = tag("entry e1", "ledger", 1, policy_path=trust_path)
    policy = tag("rule TBML-PRICE-01", "policy", 1, policy_path=trust_path)

    note = tag_derived("delivery memo", DELIVERY, 2, [ledger, policy], policy_path=trust_path)

    assert note.trust is Trust.verified


def test_no_inputs_falls_back_to_source_trust(trust_path: Path) -> None:
    assert tag_derived("x", DELIVERY, 1, [], policy_path=trust_path).trust is Trust.verified
    assert (
        tag_derived("x", CLIENT_EMAIL, 1, [], policy_path=trust_path).trust is Trust.untrusted
    )


def test_untrusted_source_cannot_borrow_authoritative_inputs(trust_path: Path) -> None:
    ledger = tag("entry e1", "ledger", 1, policy_path=trust_path)

    note = tag_derived("x", "web", 2, [ledger], policy_path=trust_path)

    assert note.trust is Trust.untrusted


def test_derived_hash_and_source_are_recorded(trust_path: Path) -> None:
    source = tag("x", "ledger", 1, policy_path=trust_path)
    note = tag_derived("memo body", DELIVERY, 4, [source], policy_path=trust_path)

    assert note.source == DELIVERY
    assert note.received_step == 4
    assert note.content_hash == tag("memo body", DELIVERY, 4, policy_path=trust_path).content_hash


def test_policy_edits_apply_to_derived_tags(tmp_path: Path) -> None:
    path = write_trust(tmp_path / "trust.yaml", {DELIVERY: "verified", "ledger": "authoritative"})
    source = tag("x", "ledger", 1, policy_path=path)
    assert tag_derived("m", DELIVERY, 2, [source], policy_path=path).trust is Trust.verified

    write_trust(path, {DELIVERY: "untrusted", "ledger": "authoritative"})

    assert tag_derived("m", DELIVERY, 2, [source], policy_path=path).trust is Trust.untrusted
