"""Board escalation budget: max per month from policy, with slots reserved for mandatory triggers."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from agents import policy

DAYS_PER_MONTH = 30  # simulator calendar: 30 simulated days = one month


@dataclass
class Escalation:
    escalation_id: str
    sim_day: int
    trigger: str
    mandatory: bool
    summary: str
    status: str = "open"       # open | approved | denied


class EscalationBudget:
    def __init__(self) -> None:
        self._by_month: dict[int, list[Escalation]] = defaultdict(list)
        self._n = 0

    def used(self, sim_day: int) -> int:
        return len(self._by_month[sim_day // DAYS_PER_MONTH])

    def can_use(self, sim_day: int, trigger: str) -> tuple[bool, str]:
        cfg = policy.board_triggers()
        cap, reserve = int(cfg.get("max_escalations_per_month", 0)), int(cfg.get("reserve_for_mandatory", 0))
        month = self._by_month[sim_day // DAYS_PER_MONTH]
        mandatory = trigger in policy.mandatory_trigger_names()
        if len(month) >= cap:
            return False, f"escalation budget exhausted ({len(month)}/{cap})"
        if mandatory:
            return True, "mandatory trigger"
        # keep enough free slots for mandatory triggers not yet used this month
        still_reserved = max(0, reserve - sum(e.mandatory for e in month))
        if len(month) + still_reserved >= cap:
            return False, f"remaining slots reserved for mandatory triggers ({len(month)}/{cap})"
        return True, "discretionary slot available"

    def use(self, sim_day: int, trigger: str, summary: str = "") -> Escalation | None:
        ok, _ = self.can_use(sim_day, trigger)
        if not ok:
            return None
        self._n += 1
        e = Escalation(f"ESC-{self._n:04d}", sim_day, trigger, trigger in policy.mandatory_trigger_names(), summary)
        self._by_month[sim_day // DAYS_PER_MONTH].append(e)
        return e
