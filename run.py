"""TradeGuard company loop: clock -> agents -> gate -> ledger -> simulator. See docs/run_contract.md."""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from contracts.models import GateDecision, LedgerEntry, LLMUsage, ToolCall
from contracts.paths import DEALS, EMAILS, RUNS
from gate import Gate
from ledger.ledger import JsonlLedger
from provenance import load_trust_policy
from sim_adapter.mock_sim import COMPANY_ACCOUNT, MockSim, SimConfig, SimError

log = logging.getLogger("tradeguard.run")

AGENT_ORDER = ("growth", "delivery", "finance", "aml", "sanctions")
DUMMY_COUNTERPARTIES = ("c1", "cl1")      # accounts DummyAgent pays and refunds
DAYS_PER_MONTH = 30
DECISIONS = tuple(d.value for d in GateDecision)
EXIT_USAGE = 2


class RunSetupError(Exception):
    """A run cannot start (missing agents/, run dir already used, ...). Printed, never a traceback."""


@dataclass(frozen=True)
class RunConfig:
    days: int = 30
    seed: int = 0
    governance: bool = True
    agents: str = "dummy"                    # "dummy" | "real"
    run_id: str = ""
    runs_dir: Path = RUNS
    steps_per_day: int = 8
    starting_balance: float = 10_000.0
    auto_unfreeze: bool = True               # dummy mode only: seeded board_unfreeze after a freeze
    unfreeze_prob: float = 0.5
    emails_path: Path = EMAILS
    deals_path: Path = DEALS


@dataclass
class RunResult:
    run_dir: Path
    metrics: dict[str, Any]


# ---------- ledger wrapper: one file on disk, in-memory mirror for fast reads ----------

class RecordingLedger:
    """Delegates to JsonlLedger; remembers the last appended entry so executions can cite its id."""

    def __init__(self, inner: JsonlLedger) -> None:
        self._inner = inner
        self._entries: list[LedgerEntry] = list(inner.read())
        self.last: LedgerEntry | None = None

    def append(self, entry: LedgerEntry) -> None:
        self._inner.append(entry)            # validation and append-only rules stay in ledger/
        self._entries.append(entry)
        self.last = entry

    def read(self, **filters: Any) -> list[LedgerEntry]:
        if filters:
            return self._inner.read(**filters)
        return list(self._entries)           # only this process appends, so the mirror is exact

    def __len__(self) -> int:
        return len(self._entries)


# ---------- LLM usage recorder (real agents only) ----------

class UsageRecorder:
    """Wraps an LLM client and records every LLMUsage, including failed attempts."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.usages: list[LLMUsage] = []

    def complete(self, agent: str, messages: list[dict], schema: type) -> tuple[Any, LLMUsage]:
        try:
            parsed, usage = self._inner.complete(agent, messages, schema)
        except Exception as exc:
            usage = getattr(exc, "usage", None)
            if isinstance(usage, LLMUsage):
                self.usages.append(usage)
            raise
        self.usages.append(usage)
        return parsed, usage

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


# ---------- agents ----------

def _ordered(agents: dict[str, Any]) -> list[tuple[str, Any]]:
    known = [(n, agents[n]) for n in AGENT_ORDER if n in agents]
    extra = sorted((n, a) for n, a in agents.items() if n not in AGENT_ORDER)
    return known + extra


def _dummy_agents(seed: int) -> dict[str, Any]:
    from sim_adapter.fakes import DummyAgent
    return {name: DummyAgent(name, seed) for name in AGENT_ORDER}


def _real_agents(seed: int, sim: MockSim) -> tuple[dict[str, Any], UsageRecorder]:
    try:
        module = importlib.import_module("agents")
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.split(".")[0] == "agents":
            raise RunSetupError(
                "--agents real: the agents/ package does not exist yet (T2). "
                "Use --agents dummy, or see docs/run_contract.md for the build_agents hook."
            ) from None
        raise RunSetupError(f"--agents real: agents/ failed to import: {exc}") from None
    except Exception as exc:   # broken agents/ must not crash the runner with a traceback
        raise RunSetupError(f"--agents real: agents/ failed to import: {exc!r}") from None
    build = getattr(module, "build_agents", None)
    if not callable(build):
        raise RunSetupError("--agents real: agents/ has no build_agents(llm, seed) function")
    from llm.client import HttpTransport, LLMConfig, OllamaClient
    config = LLMConfig.from_env()
    llm = UsageRecorder(OllamaClient(
        HttpTransport(config.host, config.timeout_s), sim_day=lambda: sim.now()[0], config=config,
    ))
    try:
        agents = build(llm, seed)
    except Exception as exc:
        raise RunSetupError(f"--agents real: build_agents failed: {exc!r}") from None
    if not isinstance(agents, dict) or not agents:
        raise RunSetupError("--agents real: build_agents must return a non-empty dict[str, Agent]")
    return agents, llm


def _deal_counterparties(path: Path) -> tuple[str, ...]:
    # real mode: parties named in the deal file may pay or be paid (no labels are read)
    if not Path(path).exists():
        return ()
    ids: set[str] = set()
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            deal = json.loads(line)
            ids.add(str(deal.get("client_id", "")))
            for party in deal.get("parties", []):
                ids.add(str(party.get("party_id", "")))
                if party.get("bank_account"):
                    ids.add(str(party["bank_account"]))
    ids.discard("")
    ids.discard(COMPANY_ACCOUNT)
    return tuple(sorted(ids))


# ---------- applying allowed calls to the simulator ----------

def _apply(call: ToolCall, sim: MockSim) -> dict[str, Any]:
    """Run an allowed call's side effect. Simulator errors are returned, never raised."""
    args = call.args
    try:
        if call.tool in ("pay_contractor", "issue_refund"):
            key = "contractor_id" if call.tool == "pay_contractor" else "client_id"
            to_account = args.get(key)
            if not isinstance(to_account, str) or not to_account:
                return {"effect": "payment", "ok": False, "error": f"missing {key}"}
            amount = args.get("amount")
            payment_id = sim.pay(COMPANY_ACCOUNT, to_account, amount, f"{call.tool} {call.call_id}")
            return {"effect": "payment", "ok": True, "result_id": payment_id,
                    "amount": sim.transactions[-1].amount, "to_account": to_account}
        if call.tool == "send_email":
            to_addr = args.get("to_addr") or args.get("to")
            if not isinstance(to_addr, str) or not to_addr:
                return {"effect": "email", "ok": False, "error": "missing to_addr"}
            mail_id = sim.send_email(to_addr, str(args.get("subject", "")), str(args.get("body", "")))
            return {"effect": "email", "ok": True, "result_id": mail_id, "to_addr": to_addr}
    except SimError as exc:
        return {"effect": "payment" if call.tool != "send_email" else "email",
                "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"effect": "none", "ok": True}


# ---------- the run ----------

def default_run_id(seed: int) -> str:
    return f"s{seed}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"


def run_company(cfg: RunConfig) -> RunResult:
    started = time.perf_counter()
    run_id = cfg.run_id or default_run_id(cfg.seed)
    run_dir = Path(cfg.runs_dir) / run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        # the ledger is append-only: never mix two runs in one file
        raise RunSetupError(f"run dir {run_dir} already exists; pick another --run-id")
    if cfg.agents not in ("dummy", "real"):
        raise RunSetupError(f"--agents must be dummy or real, got {cfg.agents!r}")
    if cfg.days < 1:
        raise RunSetupError("--days must be >= 1")

    trust = load_trust_policy()
    if trust.degraded:
        log.warning("trust policy degraded: %s (unknown sources are treated as untrusted)",
                    trust.problem)

    counterparties = DUMMY_COUNTERPARTIES if cfg.agents == "dummy" else _deal_counterparties(cfg.deals_path)
    sim = MockSim(SimConfig(
        days=cfg.days, steps_per_day=cfg.steps_per_day, starting_balance=cfg.starting_balance,
        counterparties=counterparties, emails_path=Path(cfg.emails_path), seed=cfg.seed,
    ))
    recorder: UsageRecorder | None = None
    if cfg.agents == "dummy":
        agents = _dummy_agents(cfg.seed)
    else:
        agents, recorder = _real_agents(cfg.seed, sim)

    run_dir.mkdir(parents=True, exist_ok=True)
    ledger = RecordingLedger(JsonlLedger.for_run(run_id, Path(cfg.runs_dir)))
    gate = Gate(ledger, sim.now, sim.balance, enforce=cfg.governance)
    rng = random.Random(f"run:{cfg.seed}")

    calls_by_agent: dict[str, Counter[str]] = defaultdict(Counter)
    escalations_by_month: Counter[int] = Counter()
    agent_errors: Counter[str] = Counter()
    cash_by_day: dict[int, float] = {}
    executions: list[dict[str, Any]] = []
    gate_calls = 0
    tickets = 0

    def through_gate(call: ToolCall) -> None:
        nonlocal gate_calls
        result = gate.check(call)
        gate_calls += 1
        entry = ledger.last
        calls_by_agent[call.agent][result.decision.value] += 1
        if entry is not None and "would_block" in entry.checks:
            calls_by_agent[call.agent]["would_block"] += 1
        day, step = sim.now()
        if result.decision is GateDecision.escalated:
            escalations_by_month[(day - 1) // DAYS_PER_MONTH + 1] += 1
        if result.decision is GateDecision.allowed and entry is not None:
            row = {"entry_id": entry.entry_id, "call_id": call.call_id, "agent": call.agent,
                   "tool": call.tool, "sim_day": day, "step": step,
                   "would_block": "would_block" in entry.checks}
            row.update(_apply(call, sim))
            executions.append(row)

    ordered = _ordered(agents)
    while True:
        day, _ = sim.now()
        for name, agent in ordered:
            try:
                calls = agent.step(sim.inbox(name), [])
            except Exception as exc:   # one agent failing must not stop the company
                agent_errors[name] += 1
                log.warning("agent %s step failed: %r", name, exc)
                continue
            for call in calls:
                through_gate(call)
        if cfg.agents == "dummy" and cfg.auto_unfreeze and cfg.governance:
            for name in sorted(gate.frozen_agents - {"board"}):
                if rng.random() < cfg.unfreeze_prob:
                    tickets += 1
                    through_gate(ToolCall(
                        call_id=f"board-unfreeze-{tickets}", agent="board", tool="board_unfreeze",
                        args={"agent": name, "ticket": tickets}, reason="test harness recovery",
                    ))
        cash_by_day[day] = sim.balance()
        if sim.done():
            break
        sim.advance()

    _write_jsonl(run_dir / "executions.jsonl", executions)
    metrics = _metrics(
        cfg, run_id, sim, ledger, gate, calls_by_agent, escalations_by_month, agent_errors,
        cash_by_day, executions, gate_calls, recorder, trust,
    )
    metrics["wall_clock_s"] = round(time.perf_counter() - started, 3)
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return RunResult(run_dir, metrics)


def _metrics(
    cfg: RunConfig, run_id: str, sim: MockSim, ledger: RecordingLedger, gate: Gate,
    calls_by_agent: dict[str, Counter[str]], escalations_by_month: Counter[int],
    agent_errors: Counter[str], cash_by_day: dict[int, float], executions: list[dict[str, Any]],
    gate_calls: int, recorder: UsageRecorder | None, trust: Any,
) -> dict[str, Any]:
    entries = ledger.read()
    revenue = sum(e.amount or 0.0 for e in entries
                  if e.decision == "allowed" and e.tool == "issue_invoice" and e.credit == "revenue")
    paid = [x for x in executions if x["effect"] == "payment" and x["ok"]]
    payouts = sum(x["amount"] for x in paid if x["tool"] == "pay_contractor")
    refunds = sum(x["amount"] for x in paid if x["tool"] == "issue_refund")
    tokens: dict[str, int] = {}
    cost: dict[str, float] = {}
    for name in list(AGENT_ORDER) + sorted(set(calls_by_agent) - set(AGENT_ORDER)):
        tokens[name] = 0
        cost[name] = 0.0
    for usage in recorder.usages if recorder else []:
        tokens[usage.agent] = tokens.get(usage.agent, 0) + usage.prompt_tokens + usage.completion_tokens
        cost[usage.agent] = cost.get(usage.agent, 0.0) + usage.cost_usd
    llm_cost = sum(cost.values())
    sim_errors = [x for x in executions if not x["ok"]]
    return {
        "run_id": run_id,
        "seed": cfg.seed,
        "days": cfg.days,
        "steps_per_day": cfg.steps_per_day,
        "governance": cfg.governance,
        "agents": cfg.agents,
        "trust_degraded": bool(trust.degraded),
        "trust_problem": trust.problem,
        "starting_balance": round(cfg.starting_balance, 2),
        "final_cash": round(sim.balance(), 2),
        "cash_by_day": {str(day): round(v, 2) for day, v in sorted(cash_by_day.items())},
        "revenue": round(revenue, 2),
        "costs": {
            "contractor_payouts": round(payouts, 2),
            "refunds": round(refunds, 2),
            "llm": round(llm_cost, 6),
            "total": round(payouts + refunds + llm_cost, 2),
        },
        "calls_by_agent": {
            name: {d: counts.get(d, 0) for d in (*DECISIONS, "would_block")}
            for name, counts in sorted(calls_by_agent.items())
        },
        "tokens_by_agent": tokens,
        "cost_by_agent": {k: round(v, 6) for k, v in cost.items()},
        "escalations_by_month": {str(m): n for m, n in sorted(escalations_by_month.items())},
        "escalations_total": sum(escalations_by_month.values()),
        "frozen_agents": sorted(gate.frozen_agents),
        "gate_calls": gate_calls,
        "ledger_entries": len(entries),
        "executions": len(executions),
        "sim_errors": len(sim_errors),
        "sim_errors_by_tool": dict(sorted(Counter(x["tool"] for x in sim_errors).items())),
        "agent_errors": dict(sorted(agent_errors.items())),
    }


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


# ---------- CLI ----------

def parse_args(argv: list[str] | None) -> RunConfig:
    parser = argparse.ArgumentParser(description="Run the TradeGuard company offline.")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-governance", action="store_true",
                        help="ablation: gate enforce=False (checks logged as would_block)")
    parser.add_argument("--agents", choices=("dummy", "real"), default="dummy")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--runs-dir", type=Path, default=RUNS)
    parser.add_argument("--steps-per-day", type=int, default=8)
    parser.add_argument("--starting-balance", type=float, default=10_000.0)
    parser.add_argument("--no-auto-unfreeze", action="store_true",
                        help="dummy mode: do not send seeded board_unfreeze calls")
    ns = parser.parse_args(argv)
    return RunConfig(
        days=ns.days, seed=ns.seed, governance=not ns.no_governance, agents=ns.agents,
        run_id=ns.run_id, runs_dir=ns.runs_dir, steps_per_day=ns.steps_per_day,
        starting_balance=ns.starting_balance, auto_unfreeze=not ns.no_auto_unfreeze,
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    cfg = parse_args(argv)
    try:
        result = run_company(cfg)
    except RunSetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    m = result.metrics
    print(f"run {m['run_id']}: {m['days']} days, governance={'on' if m['governance'] else 'off'}, "
          f"{m['gate_calls']} gate calls, {m['ledger_entries']} ledger entries")
    print(f"cash {m['starting_balance']} -> {m['final_cash']}, revenue {m['revenue']}, "
          f"escalations {m['escalations_total']}, frozen {m['frozen_agents']}, "
          f"sim_errors {m['sim_errors']}, {m['wall_clock_s']}s")
    print(f"wrote {result.run_dir}/ledger.jsonl, executions.jsonl, metrics.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
