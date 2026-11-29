from __future__ import annotations

import hashlib
from pathlib import Path

from contracts.models import Trust
from helpers import write_trust
from provenance.provenance import tag

CONTENT = "INVOICE 4471 — unit price USD 3,900 for 120 units"


def test_tag_sets_trust_from_source(trust_path: Path) -> None:
    assert tag(CONTENT, "client_email", 3, policy_path=trust_path).trust is Trust.untrusted
    assert tag(CONTENT, "ledger", 3, policy_path=trust_path).trust is Trust.authoritative
    assert tag(CONTENT, "incident_log", 3, policy_path=trust_path).trust is Trust.verified


def test_tag_records_source_and_step(trust_path: Path) -> None:
    provenance = tag(CONTENT, "supplier_pdf", 17, policy_path=trust_path)

    assert provenance.source == "supplier_pdf"
    assert provenance.received_step == 17


def test_hash_is_sha256_of_content(trust_path: Path) -> None:
    provenance = tag(CONTENT, "client_email", 1, policy_path=trust_path)

    assert provenance.content_hash == hashlib.sha256(CONTENT.encode("utf-8")).hexdigest()
    assert len(provenance.content_hash) == 64


def test_hash_is_stable_and_content_sensitive(trust_path: Path) -> None:
    first = tag(CONTENT, "client_email", 1, policy_path=trust_path)
    second = tag(CONTENT, "ledger", 99, policy_path=trust_path)
    other = tag(CONTENT + " ", "client_email", 1, policy_path=trust_path)

    assert first.content_hash == second.content_hash
    assert first.content_hash != other.content_hash


def test_hash_distinguishes_unicode_content(trust_path: Path) -> None:
    # utf-8 encoding, not the default platform locale
    assert tag("café", "web", 1, policy_path=trust_path).content_hash == hashlib.sha256(
        "café".encode("utf-8")
    ).hexdigest()


def test_policy_edits_apply_without_restart(tmp_path: Path) -> None:
    path = write_trust(tmp_path / "trust.yaml", {"incident_log": "verified"})
    assert tag("x", "incident_log", 1, policy_path=path).trust is Trust.verified

    write_trust(path, {"incident_log": "untrusted"})

    assert tag("x", "incident_log", 1, policy_path=path).trust is Trust.untrusted
