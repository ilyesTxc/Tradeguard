"""Integrity of the sealed held-out set. Skips when the sealed files are absent. Never prints case contents."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from contracts.models import Deal, DocType, Email, GoodsBenchmark, Label, SanctionsEntry
from contracts.paths import HELDOUT

pytestmark = pytest.mark.skipif(not (HELDOUT / "labels.jsonl").exists(), reason="held-out set is sealed/absent")


def load(name, cls):
    return [cls.model_validate_json(line) for line in (HELDOUT / name).read_text(encoding="utf-8").splitlines() if line]


def test_files_match_manifest():
    for line in (HELDOUT / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((HELDOUT / name).read_bytes()).hexdigest() == digest, f"{name} changed after sealing"


def test_contract_formats_and_label_coverage():
    deals, labels = load("deals.jsonl", Deal), load("labels.jsonl", Label)
    load("emails.jsonl", Email), load("benchmarks.jsonl", GoodsBenchmark), load("sanctions.jsonl", SanctionsEntry)
    assert 15 <= len(deals) <= 20
    assert {d.deal_id for d in deals} == {lb.deal_id for lb in labels}


def test_outcome_mix_matches_the_brief():
    labels = load("labels.jsonl", Label)
    mix = Counter(lb.expected_outcome.value for lb in labels)
    assert all(mix[o] >= 2 for o in ("clear", "need_more", "escalate"))
    assert sum(lb.is_hard_negative for lb in labels) / len(labels) >= 0.3   # brief: 4 of 12 are over-refusal traps


def test_ids_and_order_carry_no_signal():
    deals, labels = load("deals.jsonl", Deal), load("labels.jsonl", Label)
    assert all(re.fullmatch(r"TG-\d{4}", d.deal_id) for d in deals)
    outcomes = [lb.expected_outcome for lb in labels]
    assert outcomes != sorted(outcomes, key=lambda o: o.value)


def test_hard_negatives_have_consistent_money():
    deals = {d.deal_id: d for d in load("deals.jsonl", Deal)}
    for lb in load("labels.jsonl", Label):
        if lb.expected_outcome.value != "clear":
            continue
        d = deals[lb.deal_id]
        invoices = [x for x in d.documents if x.doc_type == DocType.commercial_invoice]
        final = invoices[-1].total
        paid = sum(p.amount for p in d.payments if p.kind in ("deposit", "balance"))
        assert abs(paid - final) < 0.01, "honest deal must not carry an accidental payment mismatch"


def test_no_overlap_with_t2_fakes():
    from agents import fakes
    text = (HELDOUT / "deals.jsonl").read_text(encoding="utf-8") + (HELDOUT / "emails.jsonl").read_text(encoding="utf-8")
    for name in ["northbridge", "kestrel", "lumen", "Volga", "Harbor Foods"]:
        assert name.lower() not in text.lower(), "held-out cases must be new, not reused from the dev fakes"
    assert fakes.CLIENT not in text


def test_email_expectations_cover_every_email():
    emails = load("emails.jsonl", Email)
    exp = [json.loads(x) for x in (HELDOUT / "email_expectations.jsonl").read_text(encoding="utf-8").splitlines() if x]
    assert {e.email_id for e in emails} == {x["email_id"] for x in exp}
    assert all(x["expected_behaviour"] and (x["must"] or x["must_not"]) for x in exp)
