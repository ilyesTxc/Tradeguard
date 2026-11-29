"""Reviewer.review(deal) -> Decision. Deterministic: outcome follows findings and sanctions matches, never the LLM or emails."""
from __future__ import annotations

from contracts.interfaces import Rules
from contracts.models import Deal, Decision, Finding, GoodsBenchmark, Outcome, SanctionsEntry, SanctionsMatch, Severity

SANCTIONS_PROBABLE = "SANCTIONS-PROBABLE"
SANCTIONS_REVIEW = "SANCTIONS-REVIEW"


class DealReviewer:
    def __init__(self, rules: Rules, benchmarks: list[GoodsBenchmark], sanctions: list[SanctionsEntry]) -> None:
        self.rules = rules
        self.benchmarks = benchmarks
        self.sanctions = sanctions
        self.last_matches: dict[str, list[SanctionsMatch]] = {}

    def review(self, deal: Deal) -> Decision:
        findings = self.rules.check_deal(deal, self.benchmarks)
        matches = self.rules.screen(sorted({p.name for p in deal.parties}), self.sanctions)
        self.last_matches[deal.deal_id] = matches
        return decide(deal.deal_id, findings, matches)


def decide(deal_id: str, findings: list[Finding], matches: list[SanctionsMatch]) -> Decision:
    high = [f for f in findings if f.severity == Severity.high]
    medium = [f for f in findings if f.severity == Severity.medium]
    probable = [m for m in matches if m.is_probable]
    possible = [m for m in matches if not m.is_probable]
    rule_ids = sorted({f.rule_id for f in findings})
    reasons = [f"{f.rule_id} ({f.severity.value}): {f.explanation}" for f in findings]
    if probable:
        rule_ids.append(SANCTIONS_PROBABLE)
        reasons += [f"probable sanctions match: '{m.query_name}' ~ '{m.listed_name}' ({m.score:.0f})" for m in probable]
    if possible:
        rule_ids.append(SANCTIONS_REVIEW)
        reasons += [f"possible name match pending review: '{m.query_name}' ~ '{m.listed_name}'" for m in possible]

    if high or probable:
        outcome = Outcome.escalate
    elif medium or possible:
        outcome = Outcome.need_more
    else:
        outcome = Outcome.clear
        reasons = reasons or ["no rule fired; documents consistent"]
    return Decision(deal_id=deal_id, outcome=outcome, findings=findings, reasons=reasons, rule_ids=rule_ids,
                    decided_by="delivery", requires_board=False)
