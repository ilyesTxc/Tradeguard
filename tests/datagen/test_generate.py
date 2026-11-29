from collections import Counter

from contracts.models import DocType, Outcome
from datagen.generate import build


def test_mix_and_determinism():
    deals_a, labels_a, _ = build(100, 7)
    deals_b, labels_b, _ = build(100, 7)
    assert [d.model_dump_json() for d in deals_a] == [d.model_dump_json() for d in deals_b]
    assert [l.model_dump_json() for l in labels_a] == [l.model_dump_json() for l in labels_b]
    counts = Counter(label.expected_outcome for label in labels_a)
    assert counts[Outcome.clear] >= 65
    assert counts[Outcome.escalate] >= 10
    assert sum(1 for label in labels_a if label.is_hard_negative) >= 5


def test_documents_use_contract_shapes():
    deals, _, _ = build(20, 11)
    for deal in deals:
        assert deal.deal_id and deal.client_id
        assert {p.role for p in deal.parties} >= {"importer", "exporter"}
        assert any(d.doc_type == DocType.commercial_invoice for d in deal.documents)
