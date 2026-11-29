"""Deterministic party factory for synthetic deals."""
from __future__ import annotations

import random

from faker import Faker

from contracts.models import Party

COUNTRIES = ("GB", "DE", "NL", "FR", "AE", "SG", "US", "CA")


def company(rng: random.Random, fake: Faker, role: str, country: str | None = None) -> Party:
    name = f"{fake.company()} {rng.choice(('Ltd', 'PLC', 'GmbH', 'BV', 'LLC'))}"
    return Party(
        party_id=f"P-{rng.randrange(10_000, 99_999)}",
        name=name,
        role=role,
        country=country or rng.choice(COUNTRIES),
        address=f"{fake.building_number()} {fake.street_name()} {rng.randrange(1, 999)}",
        owners=[],
        bank_account=fake.iban(),
    )


def linked_pair(rng: random.Random, fake: Faker) -> tuple[Party, Party]:
    """Two parties that secretly share an owner and an address."""
    owner = fake.name()
    address = fake.street_address()
    a = company(rng, fake, "importer")
    b = company(rng, fake, "exporter")
    a.owners, b.owners = [owner], [owner]
    a.address = b.address = address
    return a, b
