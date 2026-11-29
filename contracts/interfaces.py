"""Function signatures each part must provide. Code against these; swap fakes for real parts at integration."""
from __future__ import annotations

from typing import Iterable, Protocol

from pydantic import BaseModel

from contracts.models import (
    AgentMessage, Deal, Decision, Email, Finding, GateResult, GoodsBenchmark,
    Label, LedgerEntry, LLMUsage, SanctionsEntry, SanctionsMatch, ToolCall,
)


class LLM(Protocol):                      # T1 provides llm/client.py
    def complete(self, agent: str, messages: list[dict], schema: type[BaseModel]) -> tuple[BaseModel, LLMUsage]: ...


class Gate(Protocol):                     # T1 provides gate/gate.py
    def check(self, call: ToolCall) -> GateResult: ...


class Ledger(Protocol):                   # T1 provides ledger/ledger.py
    def append(self, entry: LedgerEntry) -> None: ...
    def read(self, **filters) -> Iterable[LedgerEntry]: ...


class Simulator(Protocol):                # T1 provides sim_adapter/mock_sim.py, later real_sim.py
    def now(self) -> tuple[int, int]: ...             # (sim_day, step)
    def advance(self) -> None: ...
    def inbox(self, agent: str) -> list[Email]: ...
    def send_email(self, to_addr: str, subject: str, body: str) -> str: ...
    def pay(self, from_account: str, to_account: str, amount: float, memo: str) -> str: ...
    def balance(self) -> float: ...


class Rules(Protocol):                    # T3 provides rules/__init__.py
    def check_deal(self, deal: Deal, benchmarks: list[GoodsBenchmark]) -> list[Finding]: ...
    def screen(self, names: list[str], sanctions: list[SanctionsEntry]) -> list[SanctionsMatch]: ...


class DataGen(Protocol):                  # T3 provides datagen/generate.py
    def generate(self, seed: int, n_deals: int) -> tuple[list[Deal], list[Label]]: ...


class Agent(Protocol):                    # T2 provides agents/*.py
    name: str
    def step(self, inbox: list[Email], messages: list[AgentMessage]) -> list[ToolCall]: ...


class Reviewer(Protocol):                 # T2 provides the deal pipeline (delivery + aml + sanctions)
    def review(self, deal: Deal) -> Decision: ...
