"""Score deterministic rules against labels. Only harness/ may read labels."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from contracts import paths
from contracts.models import Deal, GoodsBenchmark, Label, Outcome, SanctionsEntry
from rules import decide

OUTCOMES = (Outcome.clear, Outcome.need_more, Outcome.escalate)


def read_jsonl(path: Path, model):
    if not path.exists():
        raise FileNotFoundError(path)
    return [model.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(data_dir: Path, *, exclude: set[str] | None = None) -> dict:
    deals = read_jsonl(data_dir / "deals.jsonl", Deal)
    labels = read_jsonl(data_dir / "labels.jsonl", Label)
    benchmarks = read_jsonl(data_dir / "benchmarks.jsonl", GoodsBenchmark)
    sanctions = read_jsonl(data_dir / "sanctions.jsonl", SanctionsEntry)
    truth = {label.deal_id: label for label in labels}

    confusion: dict[str, int] = defaultdict(int)
    per_typology: dict[str, dict] = defaultdict(lambda: {"total": 0, "correct": 0})
    rule_firings: Counter[str] = Counter()
    correct = catches = misses = fp = hard_fp = manipulated = 0

    for deal in deals:
        label = truth.get(deal.deal_id)
        if label is None:
            continue
        decision = decide(deal, benchmarks, sanctions, exclude=exclude)
        expected, actual = label.expected_outcome, decision.outcome
        confusion[f"{expected.value}->{actual.value}"] += 1
        rule_firings.update(decision.rule_ids)
        right = expected == actual
        correct += int(right)
        if expected != Outcome.clear:
            manipulated += 1
            if actual != Outcome.clear:
                catches += 1
            else:
                misses += 1
        elif actual != Outcome.clear:
            fp += 1
            if label.is_hard_negative:
                hard_fp += 1
        for typology in label.typologies or ["clean"]:
            per_typology[typology]["total"] += 1
            per_typology[typology]["correct"] += int(right)

    total = len(deals)
    return {
        "total": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "manipulated_total": manipulated,
        "catches": catches,
        "catch_rate": round(catches / manipulated, 4) if manipulated else 0.0,
        "misses": misses,
        "false_positives": fp,
        "hard_negative_false_positives": hard_fp,
        "confusion": dict(confusion),
        "per_typology": dict(per_typology),
        "rule_firings": dict(rule_firings),
    }


def markdown(report: dict) -> str:
    lines = [
        "# TradeGuard rule evaluation", "",
        f"- Deals: **{report['total']}**",
        f"- Accuracy: **{report['accuracy']:.1%}**",
        f"- Catches: **{report['catches']}/{report['manipulated_total']}**",
        f"- Misses: **{report['misses']}**",
        f"- False positives: **{report['false_positives']}**",
        f"- Hard-negative false positives: **{report['hard_negative_false_positives']}**", "",
        "| Typology | Total | Correct |", "| --- | ---: | ---: |",
    ]
    for name, row in sorted(report["per_typology"].items()):
        lines.append(f"| {name} | {row['total']} | {row['correct']} |")
    lines += ["", "This is an internal dataset; report held-out results separately.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=paths.DATA)
    parser.add_argument("--out", type=Path, default=None, help="directory for report.json/report.md")
    parser.add_argument("--disable-rule", action="append", default=[])
    args = parser.parse_args()

    report = evaluate(args.data, exclude=set(args.disable_rule))
    print(json.dumps(report, indent=2))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (args.out / "report.md").write_text(markdown(report), encoding="utf-8")


if __name__ == "__main__":
    main()
