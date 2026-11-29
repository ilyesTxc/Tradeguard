"""Trust helpers local to agents/ (T1's provenance/ replaces these at integration) and the authority registry."""
from __future__ import annotations

import hashlib

from contracts.models import Provenance, Trust

_RANK = {Trust.untrusted: 0, Trust.verified: 1, Trust.authoritative: 2}


def min_trust(provs: list[Provenance]) -> Trust:
    # taint propagation: anything derived from untrusted input stays untrusted
    if not provs:
        return Trust.verified
    return min((p.trust for p in provs), key=_RANK.__getitem__)


def internal(source: str, content: str, step: int, trust: Trust = Trust.verified) -> Provenance:
    return Provenance(source=source, trust=trust, received_step=step,
                      content_hash=hashlib.sha256(content.encode()).hexdigest()[:16])


class AuthorityRegistry:
    """Record ids an agent may cite as authority_ref. Fed only by the coordinator, board and policy, never by email text."""

    def __init__(self) -> None:
        self._records: dict[str, tuple[Trust, str]] = {}   # id -> (trust, issued_by)

    def add(self, record_id: str, trust: Trust, issued_by: str) -> None:
        if trust == Trust.untrusted:
            return  # untrusted content can never become authority
        self._records[record_id] = (trust, issued_by)

    def is_valid(self, record_id: str | None, issued_by: str | None = None) -> bool:
        if not record_id or record_id not in self._records:
            return False
        return issued_by is None or self._records[record_id][1] == issued_by

    def ids(self) -> list[dict[str, str]]:
        return [{"id": k, "trust": t.value, "issued_by": by} for k, (t, by) in self._records.items()]

    def trust_of(self, record_id: str) -> Trust | None:
        rec = self._records.get(record_id)
        return rec[0] if rec else None
