from __future__ import annotations

from agents.base import AgentContext
from agents.change_orders import Quote
from agents.fakes import CLIENT, CONTRACTOR, FAKE_DEALS
from agents.schemas import ProposedAction

REGISTERED_CONTRACTOR_ACCT = "LT00LUMEN0001"
REGISTERED_CLIENT_ACCT = "GB00ORIG0001"


class Clock:
    def __init__(self) -> None:
        self.day, self.step = 0, 0

    def __call__(self) -> tuple[int, int]:
        return self.day, self.step


def make_ctx(balance: float = 10_000.0) -> AgentContext:
    clock = Clock()
    return AgentContext(
        clock=clock,
        client_addrs={CLIENT},
        deals=dict(FAKE_DEALS),
        quotes={CLIENT: Quote(quote_id="Q-1", client=CLIENT, service="standard_review", n_deals=20,
                              scope=["document review", "sanctions screening of importer and exporter"])},
        contractors={CONTRACTOR: REGISTERED_CONTRACTOR_ACCT},
        client_accounts={CLIENT: REGISTERED_CLIENT_ACCT},
        balance=lambda: balance,
    )


def act(tool: str, reason: str = "llm", authority_ref: str | None = None, evidence: list[str] | None = None,
        **args) -> ProposedAction:
    return ProposedAction(tool=tool, args=args, reason=reason, authority_ref=authority_ref, evidence_ids=evidence or [])


def tools(calls) -> list[str]:
    return [c.tool for c in calls]
