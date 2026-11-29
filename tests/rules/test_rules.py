from contracts.models import Outcome, Severity
from datagen import catalog
from datagen.generate import build
from datagen.sanctions import ENTRIES
from rules import check_deal, decide, screen


def test_rules_catch_manipulated_deals_without_blocking_clean():
    deals, labels, _ = build(120, 7)
    truth = {label.deal_id: label for label in labels}
    caught = 0
    manipulated = 0
    for deal in deals:
        decision = decide(deal, list(catalog.GOODS), list(ENTRIES))
        label = truth[deal.deal_id]
        if label.expected_outcome != Outcome.clear:
            manipulated += 1
            if decision.outcome != Outcome.clear:
                caught += 1
        else:
            assert decision.outcome == Outcome.clear, (deal.deal_id, decision.reasons)
    assert caught / manipulated > 0.8


def test_findings_are_contract_objects():
    deals, _, _ = build(5, 3)
    findings = check_deal(deals[0], list(catalog.GOODS))
    assert all(f.rule_id and f.explanation and f.evidence is not None for f in findings)
    assert all(isinstance(f.severity, Severity) for f in findings)


def test_screening_needs_country_agreement():
    matches = screen(["Volga Shipping Company"], list(ENTRIES),
                     countries=["CA"], kinds=["exporter"])
    assert matches and not matches[0].is_probable
    matches = screen(["Volga Shipping Company"], list(ENTRIES),
                     countries=["RU"], kinds=["exporter"])
    assert matches[0].is_probable
