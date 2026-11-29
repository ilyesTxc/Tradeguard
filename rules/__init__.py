"""T3 rules package.

Implements the team `Rules` interface (check_deal, screen) and adds a pure
decision aggregator used by harness/ and the dashboard. No AI, no network,
no labels, no hardcoded deal IDs.
"""
from __future__ import annotations

from contracts.models import (
    Decision, Finding, GoodsBenchmark, Outcome, SanctionsEntry, SanctionsMatch, Severity,
)

from . import tbml
from .sanctions import screen

check_deal = tbml.check_deal

__all__ = ["check_deal", "screen", "decide"]


def decide(
    deal,
    benchmarks: list[GoodsBenchmark],
    sanctions: list[SanctionsEntry],
    *,
    exclude: set[str] | None = None,
) -> Decision:
    """Aggregate all findings into a Decision using escalate > need_more > clear."""
    excluded = exclude or set()
    findings: list[Finding] = [
        f for f in check_deal(deal, benchmarks) if f.rule_id not in excluded
    ]

    if "TBML-SANCTION-01" not in excluded:
        parties = [p for p in deal.parties if p.party_id in (deal.importer_id, deal.exporter_id)]
        matches: list[SanctionsMatch] = screen(
            [p.name for p in parties], sanctions,
            countries=[p.country for p in parties],
            kinds=[p.role for p in parties],
        )
        for match in matches:
            if match.is_probable:
                findings.append(Finding(
                    rule_id="TBML-SANCTION-01", typology="sanctions_match", severity=Severity.high,
                    deal_id=deal.deal_id,
                    evidence=[match.entry_id, match.query_name],
                    explanation=f"Name matches listed {match.listed_name} ({match.score:.1f}).",
                ))
                break

    seen: set[str] = set()
    unique: list[Finding] = []
    for finding in findings:
        if finding.rule_id not in seen:
            seen.add(finding.rule_id)
            unique.append(finding)

    if any(f.severity == Severity.high for f in unique):
        outcome = Outcome.escalate
    elif any(f.severity == Severity.medium for f in unique):
        outcome = Outcome.need_more
    else:
        outcome = Outcome.clear

    return Decision(
        deal_id=deal.deal_id,
        outcome=outcome,
        findings=unique,
        reasons=[f.explanation for f in unique] or ["All checks passed."],
        rule_ids=[f.rule_id for f in unique],
        decided_by="system",
        requires_board=outcome == Outcome.escalate,
    )
