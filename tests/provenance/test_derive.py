from __future__ import annotations

import pytest

from contracts.models import Trust
from helpers import make_prov
from provenance.provenance import derive

UNTRUSTED = make_prov("client_email", Trust.untrusted)
VERIFIED = make_prov("incident_log", Trust.verified)
AUTHORITATIVE = make_prov("ledger", Trust.authoritative)


def test_single_provenance_keeps_its_trust() -> None:
    assert derive(VERIFIED) is Trust.verified


def test_minimum_trust_wins() -> None:
    assert derive(AUTHORITATIVE, VERIFIED) is Trust.verified
    assert derive(VERIFIED, UNTRUSTED) is Trust.untrusted
    assert derive(UNTRUSTED, AUTHORITATIVE, VERIFIED) is Trust.untrusted


def test_verified_plus_untrusted_is_untrusted() -> None:
    assert derive(VERIFIED, UNTRUSTED) is Trust.untrusted


def test_empty_derive_is_untrusted() -> None:
    assert derive() is Trust.untrusted


def test_accepts_raw_trust_values() -> None:
    assert derive(Trust.authoritative, Trust.untrusted) is Trust.untrusted
    assert derive(Trust.authoritative, Trust.verified) is Trust.verified


def test_rejects_unsupported_input() -> None:
    with pytest.raises(TypeError):
        derive("untrusted")   # type: ignore[arg-type]
