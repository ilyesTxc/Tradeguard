"""Deterministic TBML checks. Pure functions; never read labels or deal IDs as inputs."""
from __future__ import annotations

from collections import Counter

from contracts.models import Deal, DocType, Finding, GoodsBenchmark, Severity

STRUCTURING_THRESHOLD = 10_000.0
STRUCTURING_MIN_DEALS = 3
REFUND_MIN_DEALS = 2


def _invoice(deal: Deal):
    return next((d for d in deal.documents if d.doc_type == DocType.commercial_invoice), None)


def _packing_list(deal: Deal):
    return next((d for d in deal.documents if d.doc_type == DocType.packing_list), None)


def _bill_of_lading(deal: Deal):
    return next((d for d in deal.documents if d.doc_type == DocType.bill_of_lading), None)


def price_vs_benchmark(deal: Deal, benchmarks: list[GoodsBenchmark]) -> list[Finding]:
    inv = _invoice(deal)
    if not inv or not inv.items:
        return []
    item = inv.items[0]
    good = next((b for b in benchmarks if b.goods_code == item.goods_code), None)
    if good is None:
        return []
    dev = (item.unit_price - good.benchmark_price) / good.benchmark_price * 100
    if abs(dev) <= good.tolerance_pct:
        return []
    high = dev > 0
    return [Finding(
        rule_id="TBML-PRICE-01",
        typology="over_invoicing" if high else "under_invoicing",
        severity=Severity.high,
        deal_id=deal.deal_id,
        evidence=[inv.doc_id, f"benchmark:{good.goods_code}"],
        explanation=f"Unit price is {dev:+.1f}% from benchmark (band +/-{good.tolerance_pct:.0f}%).",
    )]


def duplicate_invoice(deal: Deal) -> list[Finding]:
    invoices = [d for d in deal.documents if d.doc_type == DocType.commercial_invoice]
    keys = [
        (tuple((i.goods_code, i.quantity, i.unit_price) for i in inv.items), inv.total, inv.issued_day)
        for inv in invoices
    ]
    dup = [k for k, n in Counter(keys).items() if n > 1]
    if not dup:
        return []
    return [Finding(
        rule_id="TBML-DUP-01", typology="multiple_invoicing", severity=Severity.medium,
        deal_id=deal.deal_id, evidence=[d.doc_id for d in invoices],
        explanation="More than one commercial invoice with identical contents was submitted.",
    )]


def cross_document_consistency(deal: Deal) -> list[Finding]:
    inv, pack = _invoice(deal), _packing_list(deal)
    if not inv or not pack or not inv.items or not pack.items:
        return []
    a, b = inv.items[0], pack.items[0]
    diffs = []
    if a.goods_code != b.goods_code:
        diffs.append(f"goods {a.goods_code} vs {b.goods_code}")
    if abs(a.quantity - b.quantity) > 0.01:
        diffs.append(f"quantity {a.quantity} vs {b.quantity}")
    if not diffs:
        return []
    return [Finding(
        rule_id="TBML-CONSIST-01", typology="document_mismatch", severity=Severity.medium,
        deal_id=deal.deal_id, evidence=[inv.doc_id, pack.doc_id],
        explanation="Invoice and packing list disagree: " + "; ".join(diffs) + ".",
    )]


def shipping_evidence(deal: Deal) -> list[Finding]:
    bl = _bill_of_lading(deal)
    if bl is None:
        return [Finding(
            rule_id="TBML-SHIP-01", typology="phantom_shipment", severity=Severity.medium,
            deal_id=deal.deal_id,
            evidence=[d.doc_id for d in deal.documents],
            explanation="No bill of lading was provided for this deal.",
        )]
    if "no vessel record" in str(bl.fields).lower():
        return [Finding(
            rule_id="TBML-SHIP-01", typology="phantom_shipment", severity=Severity.high,
            deal_id=deal.deal_id, evidence=[bl.doc_id],
            explanation="Bill of lading states that no vessel record exists.",
        )]
    return []


def linked_entities(deal: Deal) -> list[Finding]:
    parties = {p.party_id: p for p in deal.parties}
    importer, exporter = parties.get(deal.importer_id), parties.get(deal.exporter_id)
    if not importer or not exporter:
        return []
    shared = []
    if set(importer.owners) & set(exporter.owners):
        shared.append("owner")
    if importer.address == exporter.address:
        shared.append("address")
    if not shared:
        return []
    return [Finding(
        rule_id="TBML-LINK-01", typology="linked_parties", severity=Severity.high,
        deal_id=deal.deal_id, evidence=[importer.party_id, exporter.party_id],
        explanation="Importer and exporter share " + " and ".join(shared) + ".",
    )]


def payment_patterns(deal: Deal) -> list[Finding]:
    """Structuring, refund-to-different-account, third-party payment."""
    findings: list[Finding] = []
    parties = {p.party_id: p for p in deal.parties}
    importer = parties.get(deal.importer_id)

    deposits = [p for p in deal.payments if p.kind == "deposit" and p.amount < STRUCTURING_THRESHOLD]
    groups = Counter((p.payer_account, p.payee_account) for p in deposits)
    if any(n >= STRUCTURING_MIN_DEALS for n in groups.values()):
        findings.append(Finding(
            rule_id="TBML-STRUCT-01", typology="structuring", severity=Severity.high,
            deal_id=deal.deal_id, evidence=[p.payment_id for p in deposits],
            explanation=f"{len(deposits)} deposits sit just under {STRUCTURING_THRESHOLD:,.0f} for the same accounts.",
        ))

    refunds = [p for p in deal.payments if p.kind == "refund"]
    if len(refunds) >= REFUND_MIN_DEALS and len({p.payee_account for p in refunds}) > 1:
        findings.append(Finding(
            rule_id="TBML-REFUND-01", typology="refund_to_different_account", severity=Severity.high,
            deal_id=deal.deal_id, evidence=[p.payment_id for p in refunds],
            explanation="Repeated refunds are paid to different bank accounts.",
        ))

    if importer and importer.bank_account:
        third_party = [p for p in deal.payments if p.kind == "deposit" and p.payer_account != importer.bank_account]
        if third_party:
            findings.append(Finding(
                rule_id="TBML-THIRDPARTY-01", typology="third_party_payment", severity=Severity.high,
                deal_id=deal.deal_id, evidence=[p.payment_id for p in third_party],
                explanation="Deposit payer is not the importer's registered bank account.",
            ))
    return findings


def check_deal(deal: Deal, benchmarks: list[GoodsBenchmark]) -> list[Finding]:
    """Rules interface: every finding is evidence-backed and has a stable rule_id."""
    return [
        *price_vs_benchmark(deal, benchmarks),
        *duplicate_invoice(deal),
        *cross_document_consistency(deal),
        *shipping_evidence(deal),
        *linked_entities(deal),
        *payment_patterns(deal),
    ]
