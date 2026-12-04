from __future__ import annotations

from pathlib import Path

import pytest

from contracts.models import Trust
from helpers import write_trust
from provenance.provenance import TRUST_PATH, load_trust_policy, tag

DOCUMENTED_SOURCES = {
    "client_email": Trust.untrusted,
    "supplier_email": Trust.untrusted,
    "supplier_pdf": Trust.untrusted,
    "trade_document": Trust.untrusted,
    "web": Trust.untrusted,
    "agent:growth": Trust.verified,
    "agent:delivery": Trust.verified,
    "agent:finance": Trust.verified,
    "agent:aml": Trust.verified,
    "agent:sanctions": Trust.verified,
    "incident_log": Trust.verified,
    "ledger": Trust.authoritative,
    "policy": Trust.authoritative,
    "board": Trust.authoritative,
}


@pytest.mark.parametrize(("source", "expected"), sorted(DOCUMENTED_SOURCES.items()))
def test_shipped_policy_maps_every_source(source: str, expected: Trust) -> None:
    policy = load_trust_policy(TRUST_PATH)

    assert policy.degraded is False
    assert policy.trust_for(source) is expected
    assert tag("x", source, 1).trust is expected


def test_unknown_source_is_untrusted_without_raising() -> None:
    assert load_trust_policy(TRUST_PATH).trust_for("mystery_feed") is Trust.untrusted
    assert tag("x", "mystery_feed", 1).trust is Trust.untrusted


def test_agent_trust_is_exact_match_not_a_glob() -> None:
    policy = load_trust_policy(TRUST_PATH)

    assert policy.trust_for("agent:board") is Trust.untrusted
    assert policy.trust_for("agent:*") is Trust.untrusted
    assert policy.trust_for("agent:delivery_extra") is Trust.untrusted


def test_policy_is_read_at_call_time(tmp_path: Path) -> None:
    path = write_trust(tmp_path / "trust.yaml", {"client_email": "untrusted"})
    assert tag("x", "client_email", 1, policy_path=path).trust is Trust.untrusted

    write_trust(path, {"client_email": "authoritative"})

    assert tag("x", "client_email", 1, policy_path=path).trust is Trust.authoritative


def test_missing_policy_degrades_to_untrusted(tmp_path: Path) -> None:
    policy = load_trust_policy(tmp_path / "does_not_exist.yaml")

    assert policy.degraded is True
    assert policy.problem
    assert policy.trust_for("ledger") is Trust.untrusted


def test_malformed_yaml_degrades_to_untrusted(tmp_path: Path) -> None:
    path = tmp_path / "trust.yaml"
    path.write_text("sources: [not: a: mapping\n", encoding="utf-8")

    policy = load_trust_policy(path)

    assert policy.degraded is True
    assert policy.problem
    assert policy.trust_for("ledger") is Trust.untrusted


def test_missing_sources_map_degrades_to_untrusted(tmp_path: Path) -> None:
    path = tmp_path / "trust.yaml"
    path.write_text("something_else: {}\n", encoding="utf-8")

    policy = load_trust_policy(path)

    assert policy.degraded is True
    assert policy.problem
    assert policy.trust_for("ledger") is Trust.untrusted


def test_invalid_trust_label_is_flagged_and_untrusted(tmp_path: Path) -> None:
    path = write_trust(
        tmp_path / "trust.yaml", {"ledger": "authoritative", "board": "trusted"}
    )

    policy = load_trust_policy(path)

    assert policy.degraded is True
    assert policy.problem
    assert policy.trust_for("board") is Trust.untrusted
    assert policy.trust_for("ledger") is Trust.authoritative
