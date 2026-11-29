"""Build a realistic fake ledger before the real simulator exists.

    python -m dashboard.fakes --seed 7 --days 30

Uses the real rule engine (never labels) and writes runs/fake/{ledger.jsonl,metrics.json}.
Every entry follows contracts.LedgerEntry so the dashboard can be polished offline.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from contracts import paths
from contracts.models import AgentName, LedgerEntry, Outcome, Provenance, Trust
from datagen import catalog
from datagen.generate import build
from datagen.sanctions import ENTRIES as SANCTIONS
from rules import decide

AGENTS: tuple[AgentName, ...] = ("growth", "delivery", "finance", "aml", "sanctions")


def _entry(step: int, day: int, agent: AgentName, action: str, tool: str, *,
           deal_id: str | None = None, decision: str = "allowed", outcome: Outcome | None = None,
           rule_ids: list[str] | None = None, reason: str = "", cost_tokens: int = 0,
           cost_usd: float = 0.0, inputs: dict | None = None, checks: dict | None = None) -> LedgerEntry:
    return LedgerEntry(
        entry_id=f"LE-{step:06d}", step=step, sim_day=day, agent=agent, action=action,
        tool=tool, inputs=inputs or {}, provenance=[], rule_ids=rule_ids or [],
        checks=checks or {}, decision=decision, reason=reason, cost_tokens=cost_tokens,
        cost_usd=cost_usd, deal_id=deal_id, outcome=outcome,
    )


def make_fake_ledger(seed: int = 7, days: int = 30, out_dir: Path | None = None) -> Path:
    """Deterministic fake run. Returns the directory written."""
    rng = random.Random(seed)
    out = Path(out_dir) if out_dir else paths.RUNS / "fake"
    out.mkdir(parents=True, exist_ok=True)

    deals, _, _ = build(max(30, days * 3), seed)
    benchmarks = list(catalog.GOODS)
    entries: list[LedgerEntry] = []
    step = 0
    per_day: dict[int, dict[str, float]] = defaultdict(lambda: {"cash": 2000.0, "revenue": 0.0, "cost": 0.0})
    outcomes: Counter[str] = Counter()
    agent_usage: dict[str, dict[str, float]] = defaultdict(lambda: {"calls": 0, "tokens": 0, "cost": 0.0})

    for deal in deals:
        day = min(days, deal.submitted_day)
        decision = decide(deal, benchmarks, list(SANCTIONS))
        outcomes[decision.outcome.value] += 1
        value = sum(d.total or 0 for d in deal.documents if d.doc_type == "commercial_invoice")

        def add(agent: AgentName, action: str, tool: str, **kw) -> None:
            nonlocal step
            step += 1
            entry = _entry(step, day, agent, action, tool, deal_id=deal.deal_id, **kw)
            entries.append(entry)
            per_day[day]["cost"] += entry.cost_usd

        add("system", "deal.received", "read_deal",
            reason="Deal submitted with untrusted documents.", inputs={"deal_id": deal.deal_id})
        add("system", "permission.checked", "gate.check",
            reason="All actions pass the written gate.", checks={"gate": "pass"})
        add("aml", "rules.evaluated", "run_tbml_rules",
            rule_ids=decision.rule_ids, reason="Deterministic rules executed.",
            inputs={"finding_count": len(decision.findings)})
        add("delivery", "decision.made", "record_decision",
            decision="allowed", outcome=decision.outcome, rule_ids=decision.rule_ids,
            reason="; ".join(decision.reasons))

        if decision.outcome != Outcome.clear:
            for agent in ("aml", "sanctions", "finance"):
                tokens_in, tokens_out = rng.randrange(600, 1800), rng.randrange(100, 400)
                cost = round(tokens_in * 0.002 / 1000 + tokens_out * 0.006 / 1000, 4)
                add(agent, "agent.called", "llm.complete", reason="Simulated agent review.",
                    cost_tokens=tokens_in + tokens_out, cost_usd=cost,
                    inputs={"simulated": True, "agent": agent})
                usage = agent_usage[agent]
                usage["calls"] += 1
                usage["tokens"] += tokens_in + tokens_out
                usage["cost"] += cost

        if decision.requires_board:
            add("board", "board.escalation", "escalate_to_board", decision="escalated",
                reason="Rule findings require human approval.", rule_ids=decision.rule_ids)
        else:
            per_day[day]["revenue"] += 40.0

    metrics = {
        "seed": seed,
        "days": days,
        "deals": len(deals),
        "outcomes": dict(outcomes),
        "escalations": outcomes[Outcome.escalate.value],
        "board_budget": 5,
        "daily": [{"day": d, **per_day[d]} for d in sorted(per_day)],
        "agents": {name: {**usage, "cost": round(usage["cost"], 4)} for name, usage in agent_usage.items()},
        "total_cost_usd": round(sum(e.cost_usd for e in entries), 4),
    }
    with (out / "ledger.jsonl").open("w", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(entry.model_dump_json() + "\n")
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"wrote {len(entries)} ledger entries to {out}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    make_fake_ledger(args.seed, args.days)


if __name__ == "__main__":
    main()
