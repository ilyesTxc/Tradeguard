from __future__ import annotations

import pytest

from contracts.models import Trust
from helpers import make_prov
from provenance.provenance import is_authoritative


@pytest.mark.parametrize(
    ("trust", "expected"),
    [
        (Trust.authoritative, True),
        (Trust.verified, False),
        (Trust.untrusted, False),
    ],
)
def test_is_authoritative_on_provenance(trust: Trust, expected: bool) -> None:
    assert is_authoritative(make_prov("ledger", trust)) is expected


def test_is_authoritative_on_raw_trust() -> None:
    assert is_authoritative(Trust.authoritative) is True
    assert is_authoritative(Trust.verified) is False


def test_rejects_unsupported_input() -> None:
    with pytest.raises(TypeError):
        is_authoritative("ledger")   # type: ignore[arg-type]
