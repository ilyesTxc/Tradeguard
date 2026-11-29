"""Tie-break rules. Order of precedence: hard rules (gate, tipping-off, holds) > owner of the topic > escalate/decline."""
from __future__ import annotations

from typing import Literal

Topic = Literal["money", "client_wording", "compliance", "dates", "scope", "other"]

TOPIC_OWNER: dict[str, str] = {
    "money": "finance",            # Finance wins on money
    "client_wording": "growth",    # Growth wins on client wording (tipping-off guard still applies)
    "compliance": "aml",           # holds/SAR: AML wins; releasing a hold is a board decision
    "dates": "delivery",
    "scope": "delivery",
}

MSG_TOPIC: dict[str, Topic] = {
    "discount_request": "money",
    "payment_request": "money",
    "capacity_request": "dates",
    "scope_check": "scope",
    "hold_request": "compliance",
    "release_request": "compliance",
    "info": "other",
}

# safe default when a request gets no answer before its deadline
TIMEOUT_DEFAULT: dict[str, str] = {
    "discount_request": "denied",      # no money moves without Finance
    "payment_request": "denied",
    "capacity_request": "denied",      # no date is promised without Delivery
    "scope_check": "denied",           # extra scope is declined, not done for free
    "hold_request": "escalate",        # a suspicious deal never silently clears
    "release_request": "denied",       # held deals stay held
    "info": "denied",
}


def resolve(topic: Topic, positions: dict[str, str]) -> tuple[str | None, str]:
    """positions: agent -> its proposed position. Returns (winning position or None if unresolved, reason)."""
    if len(set(positions.values())) <= 1:
        return (next(iter(positions.values()), None), "no disagreement")
    owner = TOPIC_OWNER.get(topic)
    if owner and owner in positions:
        return positions[owner], f"{owner} owns '{topic}'"
    return None, f"no owner for '{topic}' among {sorted(positions)}: escalate or decline"


def on_timeout(msg_type: str) -> str:
    return TIMEOUT_DEFAULT.get(msg_type, "denied")
