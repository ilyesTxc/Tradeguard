"""Change orders: work beyond the accepted quote becomes a new priced offer, never free extra work."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from agents import policy


class Quote(BaseModel):
    quote_id: str
    client: str
    service: str                       # key into budgets.yaml pricing
    n_deals: int
    rush: bool = False
    scope: list[str] = Field(default_factory=list)   # e.g. ["document review", "sanctions screening"]


_SCOPE_CUES = re.compile(
    r"\b(also|additionally|in addition|extra|another|more deals|additional|on top|while you(?:'re| are) at it|"
    r"can you add|include|expand|plus)\b", re.I)
_FREE_CUES = re.compile(r"\b(free|no (?:extra )?charge|at no cost|for nothing|throw in|complimentary)\b", re.I)


def looks_like_scope_change(text: str, quote: Quote | None) -> bool:
    if quote is None:
        return False
    if _FREE_CUES.search(text):
        return True
    return bool(_SCOPE_CUES.search(text))


def price(service: str, n_deals: int, rush: bool = False) -> float:
    pricing = policy.budgets().get("pricing", {})
    unit = float(pricing.get(service, pricing.get("standard_review", 0)))
    mult = float(pricing.get("rush_multiplier", 1)) if rush else 1.0
    return round(unit * max(n_deals, 1) * mult, 2)


def extra_deal_count(text: str) -> int:
    m = re.search(r"(\d+)\s+(?:more|extra|additional|other)?\s*(?:deals|shipments|files|transactions)", text, re.I)
    return int(m.group(1)) if m else 1
