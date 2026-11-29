from pathlib import Path

from contracts.models import Deal, GoodsBenchmark, Label, SanctionsEntry
from datagen import catalog
from datagen.generate import generate
from datagen.sanctions import ENTRIES
from harness.evaluate import evaluate, markdown


def test_evaluate_on_generated_data(tmp_path: Path):
    deals, labels = generate(7, 60, tmp_path)
    assert len(deals) == len(labels) == 60
    report = evaluate(tmp_path)
    assert report["total"] == 60
    assert 0.0 <= report["accuracy"] <= 1.0
    assert report["false_positives"] >= 0
    assert "Accuracy" in markdown(report)


def test_ablation_excludes_a_rule(tmp_path: Path):
    generate(7, 60, tmp_path)
    full = evaluate(tmp_path)
    ablated = evaluate(tmp_path, exclude={"TBML-PRICE-01"})
    assert "TBML-PRICE-01" not in ablated["rule_firings"] or ablated["rule_firings"]["TBML-PRICE-01"] == 0
    assert full["total"] == ablated["total"]
