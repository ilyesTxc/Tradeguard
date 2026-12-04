"""Helpers shared by the provenance tests (kept out of conftest to avoid fixture magic)."""
from __future__ import annotations

from pathlib import Path

import yaml

from contracts.models import Provenance, Trust

DEFAULT_SOURCES: dict[str, str] = {
    "client_email": "untrusted",
    "supplier_email": "untrusted",
    "supplier_pdf": "untrusted",
    "trade_document": "untrusted",
    "web": "untrusted",
    "agent:growth": "verified",
    "agent:delivery": "verified",
    "agent:finance": "verified",
    "agent:aml": "verified",
    "agent:sanctions": "verified",
    "incident_log": "verified",
    "ledger": "authoritative",
    "policy": "authoritative",
    "board": "authoritative",
}


def write_trust(path: Path, sources: dict[str, str] | None = None) -> Path:
    path.write_text(
        yaml.safe_dump({"sources": dict(DEFAULT_SOURCES if sources is None else sources)}),
        encoding="utf-8",
    )
    return path


def make_prov(source: str, trust: Trust, step: int = 1) -> Provenance:
    return Provenance(source=source, trust=trust, received_step=step, content_hash="0" * 64)
