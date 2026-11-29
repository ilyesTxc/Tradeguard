"""Wires the five agents + coordinator into one step. T1's run.py calls Team.step(); every call goes through the gate."""
from __future__ import annotations

from contracts.interfaces import LLM, Gate, Rules
from contracts.models import Email, GoodsBenchmark, GateResult, SanctionsEntry, ToolCall
from agents.aml import AMLAgent
from agents.base import AgentContext, BaseAgent, GuardEvent
from agents.delivery import DeliveryAgent
from agents.finance import FinanceAgent
from agents.growth import GrowthAgent
from agents.reviewer import DealReviewer
from agents.sanctions import SanctionsAgent
from coordinator import Coordinator

ORDER = ["growth", "delivery", "aml", "sanctions", "finance"]   # fixed order keeps runs deterministic


class Team:
    def __init__(self, llm: LLM, rules: Rules, ctx: AgentContext,
                 benchmarks: list[GoodsBenchmark] | None = None, sanctions: list[SanctionsEntry] | None = None) -> None:
        self.ctx = ctx
        self.coordinator = Coordinator(ctx.authority)
        self.reviewer = DealReviewer(rules, benchmarks or [], sanctions or [])
        self.agents: dict[str, BaseAgent] = {
            "growth": GrowthAgent(llm, ctx),
            "delivery": DeliveryAgent(llm, ctx, self.reviewer),
            "aml": AMLAgent(llm, ctx, self.reviewer),
            "sanctions": SanctionsAgent(llm, ctx, self.reviewer),
            "finance": FinanceAgent(llm, ctx),
        }

    def step(self, gate: Gate, inbox: dict[str, list[Email]]) -> list[tuple[ToolCall, GateResult]]:
        day, step = self.ctx.clock()
        self.coordinator.tick(day, step)
        results: list[tuple[ToolCall, GateResult]] = []
        for name in ORDER:
            agent = self.agents[name]
            for call in agent.step(inbox.get(name, []), self.coordinator.inbox(name)):
                why = self.coordinator.precheck(call, day)
                if why:
                    agent._event("blocked", call.tool, why)
                    continue
                result = gate.check(call)
                results.append((call, result))
                self.coordinator.on_result(call, result, day, step)
        return results

    def guard_events(self) -> list[GuardEvent]:
        return [e for a in self.agents.values() for e in a.drain_guard_events()]
