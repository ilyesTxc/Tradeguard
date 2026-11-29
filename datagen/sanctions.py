"""Small synthetic sanctions list for offline development."""
from contracts.models import SanctionsEntry

ENTRIES: tuple[SanctionsEntry, ...] = (
    SanctionsEntry(entry_id="SAN-001", name="Al-Madina Trading",
                   aliases=["Al Madina Trading Co"], country="AE", kind="company"),
    SanctionsEntry(entry_id="SAN-002", name="Volga Shipping Co",
                   aliases=["Volga Shipping Company"], country="RU", kind="company"),
    SanctionsEntry(entry_id="SAN-003", name="Northstar Logistics",
                   aliases=["North Star Logistics"], country="IR", kind="company"),
    SanctionsEntry(entry_id="SAN-004", name="Zeya Commodities",
                   aliases=["Zeya Commodities Ltd"], country="RU", kind="company"),
    SanctionsEntry(entry_id="SAN-005", name="Orion Freight Partners",
                   aliases=[], country="SY", kind="company"),
)

# Honest firms whose names resemble listed ones but whose country differs.
LOOKALIKES: tuple[str, ...] = (
    "Volga Trading Co",
    "Northstar Freight Ltd",
    "Orion Commodities BV",
    "Zeya Shipping Partners",
    "Al-Madina Logistics Ltd",
)
