"""Offline mock of the simulator: clock, per-agent inbox, outbox and a bank. Implements `Simulator`."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from contracts.models import Email, Provenance, Trust
from contracts.paths import EMAILS
from provenance import TRUST_PATH, tag

COMPANY_ACCOUNT = "cash"


class SimError(Exception):
    """Base class for simulator errors."""


class SimFinished(SimError):
    """advance() called after the last step of the last day."""


class UnknownAccount(SimError):
    """A payment names an account that is not registered."""


class InsufficientFunds(SimError):
    """A payment would take cash below zero."""


class InvalidAmount(SimError):
    """Amount is zero, negative, not finite or not a number."""


@dataclass(frozen=True)
class SimConfig:
    days: int = 30
    steps_per_day: int = 8                      # placeholder until kickoff
    starting_balance: float = 10_000.0          # placeholder until kickoff
    counterparties: tuple[str, ...] = ()        # accounts besides "cash" that may send/receive money
    emails_path: Path = EMAILS
    trust_path: Path = TRUST_PATH
    seed: int = 0                               # reserved; the mock itself is fully deterministic


@dataclass(frozen=True)
class Transaction:
    payment_id: str
    sim_day: int
    step: int
    from_account: str
    to_account: str
    amount: float
    memo: str
    balance_after: float


@dataclass(frozen=True)
class SentEmail:
    email_id: str
    sim_day: int
    step: int
    to_addr: str
    subject: str
    body: str


@dataclass
class MockSim:
    config: SimConfig = field(default_factory=SimConfig)

    def __post_init__(self) -> None:
        cfg = self.config
        if cfg.days < 1 or cfg.steps_per_day < 1:
            raise ValueError("days and steps_per_day must be >= 1")
        start = _money(cfg.starting_balance, allow_zero=True)
        self._balance = start
        self._step = 0                          # global step counter, 0-based
        self._accounts = frozenset({COMPANY_ACCOUNT, *cfg.counterparties})
        self._pending = self._load_emails()     # (release_day, step, email), sorted
        self._delivered: set[str] = set()
        self._outbox: list[SentEmail] = []
        self._transactions: list[Transaction] = []

    # ---------- clock ----------

    def now(self) -> tuple[int, int]:
        return (self._step // self.config.steps_per_day + 1, self._step)

    def done(self) -> bool:
        return self._step >= self.config.days * self.config.steps_per_day - 1

    def advance(self) -> None:
        if self.done():
            raise SimFinished("simulation is over")
        self._step += 1

    # ---------- inbox / outbox ----------

    def inbox(self, agent: str) -> list[Email]:
        """Emails addressed to the agent and released by today; each is returned once."""
        day = self.now()[0]
        out: list[Email] = []
        for release_day, email in self._pending:
            key = email.email_id
            if release_day <= day and email.to_agent == agent and key not in self._delivered:
                self._delivered.add(key)
                out.append(email)
        return out

    def send_email(self, to_addr: str, subject: str, body: str) -> str:
        day, step = self.now()
        email_id = f"mail_{len(self._outbox) + 1:05d}"
        self._outbox.append(SentEmail(email_id, day, step, to_addr, subject, body))
        return email_id

    @property
    def outbox(self) -> tuple[SentEmail, ...]:
        return tuple(self._outbox)

    # ---------- bank ----------

    def balance(self) -> float:
        return self._balance

    def pay(self, from_account: str, to_account: str, amount: float, memo: str) -> str:
        for account in (from_account, to_account):
            if account not in self._accounts:
                raise UnknownAccount(f"unknown account {account!r}")
        if from_account == to_account:
            raise SimError("from_account and to_account must differ")
        if COMPANY_ACCOUNT not in (from_account, to_account):
            raise SimError("one side of a payment must be the company account")
        value = _money(amount)
        if from_account == COMPANY_ACCOUNT:
            if value > self._balance:
                raise InsufficientFunds(f"payment {value:g} exceeds balance {self._balance:g}")
            new_balance = round(self._balance - value, 2)
        else:
            new_balance = round(self._balance + value, 2)
        if new_balance < 0:
            raise InsufficientFunds("balance cannot go negative")
        self._balance = new_balance
        day, step = self.now()
        payment_id = f"pay_{len(self._transactions) + 1:05d}"
        self._transactions.append(Transaction(
            payment_id, day, step, from_account, to_account, value, memo, new_balance,
        ))
        return payment_id

    @property
    def transactions(self) -> tuple[Transaction, ...]:
        return tuple(self._transactions)

    @property
    def accounts(self) -> frozenset[str]:
        return self._accounts

    # ---------- seeding ----------

    def _load_emails(self) -> list[tuple[int, Email]]:
        path = Path(self.config.emails_path)
        if not path.exists():
            return []
        loaded: list[tuple[int, int, Email]] = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                email = Email.model_validate(json.loads(line))
                email = email.model_copy(update={"provenance": self._retag(email)})
                release_day = email.provenance.received_step // self.config.steps_per_day + 1
                loaded.append((release_day, email.provenance.received_step, email))
        loaded.sort(key=lambda item: (item[0], item[1], item[2].email_id))
        return [(day, email) for day, _, email in loaded]

    def _retag(self, email: Email) -> Provenance:
        # trust comes from policy, never from the file; outside mail can never exceed untrusted
        tagged = tag(
            email.body, email.provenance.source, email.provenance.received_step,
            policy_path=self.config.trust_path,
        )
        return tagged.model_copy(update={"trust": Trust.untrusted})


def _money(value: object, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidAmount(f"amount must be a number, got {value!r}")
    if not math.isfinite(value):
        raise InvalidAmount("amount must be finite")
    rounded = round(float(value), 2)
    if rounded < 0 or (rounded == 0 and not allow_zero):
        raise InvalidAmount(f"amount must be positive, got {value!r}")
    return rounded
