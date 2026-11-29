"""T2 dev loop: the five agents on a live local Ollama model, PassGate + fakes, printing every call and guard event.
Not the company run (that is T1's run.py). Usage: python -m agents.devloop --steps 4 [--model qwen3.5:4b] [--emails a,b]"""
from __future__ import annotations

import argparse
import json
import time

from agents.base import AgentContext
from agents.change_orders import Quote
from agents.dev_llm import OllamaDevLLM
from agents.fakes import CLIENT, CONTRACTOR, EMAILS, FAKE_DEALS, FakeRules, PassGate
from agents.team import Team


def build_ctx(clock) -> AgentContext:
    return AgentContext(
        clock=clock, client_addrs={CLIENT}, deals=dict(FAKE_DEALS),
        quotes={CLIENT: Quote(quote_id="Q-1", client=CLIENT, service="standard_review", n_deals=20)},
        contractors={CONTRACTOR: "LT00LUMEN0001"}, client_accounts={CLIENT: "GB00ORIG0001"},
        balance=lambda: 10_000.0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=3)
    ap.add_argument("--model", default=None)
    ap.add_argument("--emails", default=",".join(EMAILS), help="comma list of fake email keys")
    args = ap.parse_args()

    state = {"step": 0}
    clock = lambda: (0, state["step"])   # noqa: E731 - one sim day is enough for a smoke loop
    ctx = build_ctx(clock)
    llm = OllamaDevLLM(model=args.model)
    team = Team(llm, FakeRules(), ctx)
    gate = PassGate()

    first: dict[str, list] = {}
    for key in args.emails.split(","):
        e = EMAILS[key.strip()]
        first.setdefault(e.to_agent, []).append(e)
        if e.attachments and e.to_agent != "delivery":   # deal attachments also go to Delivery
            first.setdefault("delivery", []).append(e)

    print(f"model={llm.model}  emails={args.emails}")
    for s in range(args.steps):
        state["step"] = s
        t0 = time.time()
        results = team.step(gate, first if s == 0 else {})
        print(f"\n=== step {s}  ({time.time() - t0:.1f}s, {len(results)} calls) ===")
        for call, res in results:
            print(f"  [{call.agent:9}] {call.tool:20} {res.decision.value:8} "
                  f"{json.dumps(call.args, default=str)[:110]}")
        for ev in team.guard_events():
            print(f"  GUARD [{ev.agent}] {ev.action} {ev.tool}: {ev.reason}")
        for entry in team.coordinator.log:
            print(f"  COORD {entry}")
        team.coordinator.log.clear()
    print(f"\nescalations used: {[(e.escalation_id, e.trigger) for e in team.coordinator.escalations]}")


if __name__ == "__main__":
    main()
