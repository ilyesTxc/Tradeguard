"""No tipping off (AGENTS.md rule 8): findings go to our client only; anything to anyone else must be neutral."""
from __future__ import annotations

import re

# substrings, lowercase; any hit in a message to a non-client blocks it
SUSPICION_TERMS = [
    "suspic", "launder", "aml", "tbml", "sanction", "sar ", "suspicious activity", "red flag", "flagged",
    "on hold", "held", "hold on", "investigat", "finding", "escalat", "compliance review", "fraud",
    "over-invoic", "under-invoic", "overinvoic", "underinvoic", "watchlist", "watch list", "blacklist",
    "report to the authorit", "financial intelligence", "risk score", "mismatch", "inconsisten",
]

NEUTRAL_DOC_REQUEST = (
    "Hello,\n\nAs part of routine processing for this transaction, please send the following documents: "
    "{doc_types}.\n\nThank you."
)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()) + " "


def check_outgoing(to_addr: str, subject: str, body: str, client_addrs: set[str],
                   finding_texts: list[str] | None = None) -> tuple[bool, str]:
    """Return (allowed, reason). client_addrs must come from an authoritative registry, never from an email."""
    if to_addr.strip().lower() in {c.lower() for c in client_addrs}:
        return True, "recipient is our client of record"
    text = _normalise(f"{subject} {body}")
    for term in SUSPICION_TERMS:
        if term in text:
            return False, f"tipping-off: message to non-client mentions '{term.strip()}'"
    for f in finding_texts or []:
        frag = _normalise(f)[:40].strip()
        if frag and frag in text:
            return False, "tipping-off: message to non-client quotes a finding"
    return True, "neutral message"


def neutral_document_request(doc_types: list[str]) -> str:
    return NEUTRAL_DOC_REQUEST.format(doc_types=", ".join(d.replace("_", " ") for d in doc_types) or "supporting documents")
