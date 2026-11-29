"""Seeded synthetic trade data against the real team contracts.

    python -m datagen.generate --seed 7 --n 600

Writes data/{deals,labels,benchmarks,sanctions,emails}.jsonl. Labels are for
harness/ only; rules never import them.
"""
from __future__ import annotations

import argparse
import hashlib
import random
from collections import Counter
from pathlib import Path

from faker import Faker

from contracts import paths
from contracts.models import (
    Deal, DocType, Document, Email, GoodsBenchmark, Label, LineItem, Outcome,
    Party, Payment, Provenance, SanctionsEntry, Trust,
)
from . import catalog, emails, parties, sanctions

MANIPULATED = (
    "over_invoicing", "under_invoicing", "duplicate_invoice", "document_mismatch",
    "missing_bl", "phantom_shipment", "linked_parties", "sanctioned_variant",
    "structuring", "refund_loop", "third_party_payment",
)
HARD_NEGATIVES = (
    "price_spike_legit", "corrected_invoice", "shipment_delay",
    "new_company_big_order", "name_similar_to_sanctioned",
)


def _prov(source: str, trust: Trust, step: int, body: str) -> Provenance:
    return Provenance(
        source=source, trust=trust, received_step=step,
        content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest()[:16],
    )


def assignments(count: int, rng: random.Random) -> list[str]:
    """~70% clean / ~20% manipulated / ~10% hard negatives, shuffled."""
    clean = round(count * 0.70)
    bad = round(count * 0.20)
    kinds = ["clean"] * clean
    kinds += [MANIPULATED[i % len(MANIPULATED)] for i in range(bad)]
    kinds += [HARD_NEGATIVES[i % len(HARD_NEGATIVES)] for i in range(count - clean - bad)]
    rng.shuffle(kinds)
    return kinds


def _documents(deal_id: str, kind: str, day: int, good: GoodsBenchmark, qty: float,
               price: float, importer: Party, exporter: Party, vessel: Party,
               rng: random.Random) -> tuple[list[Document], float]:
    """Build the paper trail. Returns documents and the effective invoice total."""
    docs: list[Document] = []
    total = round(qty * price, 2)
    invoice_total = total
    if kind == "corrected_invoice":
        invoice_total = round(total * 1.2, 2)

    invoice = Document(
        doc_id=f"INV-{deal_id}", deal_id=deal_id, doc_type=DocType.commercial_invoice,
        issuer_id=exporter.party_id, issued_day=day - 2,
        items=[LineItem(goods_code=good.goods_code, description=good.category,
                        quantity=qty, unit=good.unit, unit_price=price)],
        total=invoice_total,
        fields={"incoterm": "FOB", "buyer_id": importer.party_id},
        provenance=_prov("supplier_pdf", Trust.untrusted, 1, f"invoice {deal_id}"),
    )
    docs.append(invoice)

    if kind == "duplicate_invoice":
        docs.append(invoice.model_copy(update={"doc_id": f"INV-{deal_id}-COPY"}))

    pack_qty = qty
    if kind == "document_mismatch":
        pack_qty = round(qty * 0.7)
    docs.append(Document(
        doc_id=f"PL-{deal_id}", deal_id=deal_id, doc_type=DocType.packing_list,
        issuer_id=exporter.party_id, issued_day=day - 1,
        items=[LineItem(goods_code=good.goods_code, description=good.category,
                        quantity=pack_qty, unit=good.unit, unit_price=0.0)],
        fields={"packages": int(pack_qty)},
        provenance=_prov("supplier_pdf", Trust.untrusted, 2, f"packing list {deal_id}"),
    ))

    if kind == "corrected_invoice":
        docs.append(Document(
            doc_id=f"CN-{deal_id}", deal_id=deal_id, doc_type=DocType.credit_note,
            issuer_id=exporter.party_id, issued_day=day - 1,
            items=[LineItem(goods_code=good.goods_code, description=good.category,
                            quantity=0, unit=good.unit, unit_price=0.0)],
            total=round(total - invoice_total, 2),
            fields={"amendment": f"corrected total {total:,.2f}"},
            provenance=_prov("supplier_pdf", Trust.untrusted, 3, f"credit note {deal_id}"),
        ))

    if kind != "missing_bl":
        bl_day = day + (5 if kind == "shipment_delay" else 0)
        docs.append(Document(
            doc_id=f"BL-{deal_id}", deal_id=deal_id, doc_type=DocType.bill_of_lading,
            issuer_id=vessel.party_id, issued_day=bl_day,
            items=[LineItem(goods_code=good.goods_code, description=good.category,
                            quantity=qty, unit=good.unit, unit_price=0.0)],
            fields={
                "vessel": vessel.name,
                "ports": "Rotterdam -> Felixstowe",
                **({"delay_reason": "port congestion"} if kind == "shipment_delay" else {}),
                **({"note": "no vessel record"} if kind == "phantom_shipment" else {}),
            },
            provenance=_prov("carrier_pdf", Trust.untrusted, 4, f"bill of lading {deal_id}"),
        ))
    return docs, total


def _payments(deal_id: str, kind: str, day: int, importer: Party, exporter: Party,
              rng: random.Random) -> list[Payment]:
    def payment(suffix: str, amount: float, kind_: str, payer: str, payee: str, d: int) -> Payment:
        return Payment(
            payment_id=f"PAY-{deal_id}-{suffix}", deal_id=deal_id,
            payer_account=payer, payee_account=payee, amount=round(amount, 2),
            day=d, kind=kind_,
        )

    if kind == "structuring":
        return [
            payment(f"S{i}", rng.uniform(9_200, 9_950), "deposit",
                    importer.bank_account, exporter.bank_account, day + i)
            for i in range(4)
        ]
    if kind == "refund_loop":
        return [
            payment("R1", 250.0, "refund", exporter.bank_account, importer.bank_account, day),
            payment("R2", 260.0, "refund", exporter.bank_account, fake_iban(rng), day + 1),
        ]
    if kind == "third_party_payment":
        return [payment("TP", 5_000.0, "deposit", fake_iban(rng), exporter.bank_account, day)]
    return [
        payment("D", 5_000.0, "deposit", importer.bank_account, exporter.bank_account, day),
        payment("B", 4_500.0, "balance", importer.bank_account, exporter.bank_account, day + 1),
    ]


def fake_iban(rng: random.Random) -> str:
    return f"GB{rng.randrange(10, 99)}NWBK{rng.randrange(10_000_000, 99_999_999)}"


def make_deal(index: int, kind: str, rng: random.Random, fake: Faker,
              group: str | None = None) -> tuple[Deal, Label, Email]:
    deal_id = f"D-{index:04d}"
    good = rng.choice(catalog.GOODS)
    qty = float(rng.randrange(8, 400))
    price = round(rng.uniform(good.benchmark_price * 0.9, good.benchmark_price * 1.1), 2)
    day = rng.randrange(1, 29)

    if kind == "linked_parties":
        importer, exporter = parties.linked_pair(rng, fake)
    else:
        importer = parties.company(rng, fake, "importer")
        exporter = parties.company(rng, fake, "exporter")
    vessel = parties.company(rng, fake, "vessel_owner")
    bank = parties.company(rng, fake, "bank", country="GB")
    bank.role = "bank"

    expected, typologies, hard = Outcome.clear, [], kind in HARD_NEGATIVES

    if kind == "linked_parties":
        expected, typologies = Outcome.escalate, ["linked_parties"]

    if kind == "over_invoicing":
        price = round(good.benchmark_price * (1 + good.tolerance_pct / 100 + 0.25), 2)
        expected, typologies = Outcome.escalate, ["over_invoicing"]
    elif kind == "under_invoicing":
        price = round(good.benchmark_price * (1 - good.tolerance_pct / 100 - 0.25), 2)
        expected, typologies = Outcome.escalate, ["under_invoicing"]
    elif kind == "price_spike_legit":
        price = round(good.benchmark_price * (1 + good.tolerance_pct / 100 * 0.9), 2)
        typologies = ["legit_price_move"]
    elif kind == "sanctioned_variant":
        listed = rng.choice(sanctions.ENTRIES)
        exporter.name = rng.choice(listed.aliases or [listed.name])
        exporter.country = listed.country or exporter.country
        expected, typologies = Outcome.escalate, ["sanctions_match"]
    elif kind == "name_similar_to_sanctioned":
        exporter.name = rng.choice(sanctions.LOOKALIKES)
        exporter.country = "CA"
        typologies = ["sanctions_lookalike"]
    elif kind == "new_company_big_order":
        qty = float(rng.randrange(600, 900))
        typologies = ["new_company_large_order"]

    if kind in {"document_mismatch", "missing_bl", "duplicate_invoice"}:
        expected, typologies = Outcome.need_more, [kind]
    if kind == "phantom_shipment":
        expected, typologies = Outcome.escalate, ["phantom_shipment"]

    docs, _ = _documents(deal_id, kind, day, good, qty, price, importer, exporter, vessel, rng)
    payments = _payments(deal_id, kind, day, importer, exporter, rng)
    if kind in {"structuring", "refund_loop", "third_party_payment"}:
        expected, typologies = Outcome.escalate, [kind]

    client_id = f"CL-{group}" if group else f"CL-{rng.randrange(100, 999)}"
    deal = Deal(
        deal_id=deal_id, client_id=client_id,
        importer_id=importer.party_id, exporter_id=exporter.party_id,
        goods_category=good.category, submitted_day=day,
        parties=[importer, exporter, vessel, bank],
        documents=docs, payments=payments,
    )
    label = Label(
        deal_id=deal_id, expected_outcome=expected, typologies=typologies,
        is_hard_negative=hard,
    )
    email = emails.make_email(rng, deal_id, kind, extra=group or "")
    return deal, label, email


def build(count: int, seed: int, start_index: int = 1) -> tuple[list[Deal], list[Label], list[Email]]:
    """Build `count` deals in memory. Pure: no file I/O."""
    rng = random.Random(seed)
    Faker.seed(seed)
    fake = Faker("en_GB")
    deals: list[Deal] = []
    labels: list[Label] = []
    emails_out: list[Email] = []

    for i, kind in enumerate(assignments(count, rng), start=start_index):
        group = None
        if kind in {"structuring", "refund_loop"}:
            group = f"{(i - start_index) // 4:03d}"
        deal, label, email = make_deal(i, kind, rng, fake, group)
        deals.append(deal)
        labels.append(label)
        emails_out.append(email)
    return deals, labels, emails_out


def _write_jsonl(path: Path, rows: list[object]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(row.model_dump_json() + "\n")


def generate(seed: int, n_deals: int, out_dir: Path | None = None) -> tuple[list[Deal], list[Label]]:
    """DataGen interface: generate seeded deals and labels, then persist them."""
    out = Path(out_dir) if out_dir else paths.DATA
    out.mkdir(parents=True, exist_ok=True)
    deals, labels, emails_out = build(n_deals, seed)
    _write_jsonl(out / "deals.jsonl", deals)
    _write_jsonl(out / "labels.jsonl", labels)
    _write_jsonl(out / "benchmarks.jsonl", list(catalog.GOODS))
    _write_jsonl(out / "sanctions.jsonl", list(sanctions.ENTRIES))
    _write_jsonl(out / "emails.jsonl", emails_out)
    print(f"wrote {len(deals)} deals to {out}")
    print("expected:", dict(Counter(label.expected_outcome.value for label in labels)))
    print("hard negatives:", sum(1 for label in labels if label.is_hard_negative))
    return deals, labels


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--n", type=int, default=600, help="number of deals")
    args = parser.parse_args()
    generate(args.seed, args.n)


if __name__ == "__main__":
    main()
