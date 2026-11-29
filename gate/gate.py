"""The gate: every agent action passes these checks and lands in the ledger exactly once."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol, get_args

from pydantic import ValidationError

from contracts.models import (
    AgentName,
    GateDecision,
    GateResult,
    LedgerEntry,
    Outcome,
    ToolCall,
    Trust,
)
from contracts.paths import POLICY
from gate.policy import (
    DEFAULT_RULE_IDS,
    GateConfigError,
    GatePolicy,
    load_gate_policy,
    policy_rule_exists,
)
from provenance import is_authoritative

AGENT_NAMES = frozenset(get_args(AgentName))
SENSITIVE_KEYS = frozenset(
    {
        "name", "full_name", "address", "email", "phone", "account", "bank_account",
        "iban", "swift", "tax_id", "passport", "dob", "owner", "owners", "beneficiary",
    }
)


class LedgerLike(Protocol):
    def append(self, entry: LedgerEntry) -> None: ...
    def read(self, **filters: Any) -> Iterable[LedgerEntry]: ...


@dataclass(frozen=True)
class CheckOutcome:
    name: str
    passed: bool
    decision: GateDecision
    reason: str
    rule_id: str
    detail: dict[str, str] = field(default_factory=dict)


class Gate:
    """Implements contracts.interfaces.Gate with injected ledger, clock, cash and policy dir."""

    def __init__(
        self,
        ledger: LedgerLike,
        clock: Callable[[], tuple[int, int]],
        cash_balance: Callable[[], float],
        policy_dir: Path | str = POLICY,
        *,
        enforce: bool = True,
    ) -> None:
        self._ledger = ledger
        self._clock = clock
        self._cash = cash_balance
        self._policy_dir = Path(policy_dir)
        self.enforce = bool(enforce)
        self._frozen: set[str] = set()
        self._load_frozen()

    # ---------- freeze controls (tools also go through check) ----------

    def freeze(self, agent: str, reason: str = "") -> None:
        self._frozen.add(str(agent))

    def unfreeze(self, agent: str, reason: str = "") -> None:
        self._frozen.discard(str(agent))

    def is_frozen(self, agent: str) -> bool:
        return str(agent) in self._frozen

    @property
    def frozen_agents(self) -> frozenset[str]:
        return frozenset(self._frozen)

    # ---------- main entry point ----------

    def check(self, call: ToolCall) -> GateResult:
        sim_day, step = self._clock()
        try:
            call = _coerce_call(call)
        except (ValidationError, TypeError, ValueError) as exc:
            return self._bad_input(call, sim_day, step, exc)

        entries = list(self._ledger.read())
        try:
            policy = load_gate_policy(self._policy_dir)   # limits are read at call time
        except GateConfigError as exc:
            reason = f"policy unavailable: {exc}"
            return self._record(
                call=call, sim_day=sim_day, step=step, entries=entries,
                decision=GateDecision.blocked, reason=reason,
                checks={"policy": "fail"}, rule_ids=[DEFAULT_RULE_IDS["policy"]],
                ledger_decision="blocked", policy=None,
            )

        checkers: list[tuple[str, Callable[[], CheckOutcome]]] = [
            ("tool_allowlist", lambda: self._check_tool(call, policy)),
            ("frozen", lambda: self._check_frozen(call, policy)),
            ("board_args", lambda: self._check_board_args(call, policy)),
            ("loop_detector", lambda: self._check_loop(call, policy, entries, step)),
            ("idempotency", lambda: self._check_idempotency(call, policy, entries)),
            ("limits", lambda: self._check_limits(call, policy, entries, sim_day)),
            ("authority", lambda: self._check_authority(call, policy, entries)),
        ]

        checks: dict[str, str] = {}
        applied: list[str] = []
        failures: list[CheckOutcome] = []
        for index, (name, run) in enumerate(checkers):
            outcome = run()
            applied.append(outcome.rule_id)
            checks.update(outcome.detail)
            if outcome.passed:
                checks[name] = "pass"
                continue
            if self.enforce:   # first failing check decides; later checks are skipped
                checks[name] = "fail"
                failures.append(outcome)
                for later_name, _ in checkers[index + 1:]:
                    checks[later_name] = "skipped"
                break
            checks[name] = "would_block"
            checks.setdefault("would_block", name)
            failures.append(outcome)

        if not failures:
            decision = GateDecision.allowed
            reason = "all gate checks passed"
        elif self.enforce:
            decision = failures[0].decision
            reason = failures[0].reason
        else:
            first = failures[0]
            decision = GateDecision.allowed
            reason = (
                f"enforce=False; would have been {first.decision.value} "
                f"by {first.name}: {first.reason}"
            )

        ledger_decision = decision.value
        if decision == GateDecision.allowed and call.agent == "board":
            if call.tool == "board_approve":
                ledger_decision = "approved"
            elif call.tool == "board_deny":
                ledger_decision = "denied"
        if not failures and ledger_decision == "approved":
            reason = "board approval recorded"
        elif not failures and ledger_decision == "denied":
            reason = "board denial recorded"

        escalation_id = None
        if decision == GateDecision.escalated:
            raw = (
                f"{call.call_id}|{call.agent}|{call.tool}|"
                f"{_args_hash(call.args)}|{sim_day}|{step}"
            )
            escalation_id = "esc_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

        return self._record(
            call=call, sim_day=sim_day, step=step, entries=entries,
            decision=decision, reason=reason, checks=checks,
            rule_ids=_unique(applied), ledger_decision=ledger_decision,
            policy=policy, escalation_id=escalation_id,
        )

    # ---------- checks ----------

    def _check_tool(self, call: ToolCall, policy: GatePolicy) -> CheckOutcome:
        agent = policy.agents.get(call.agent)
        if agent is None:
            return CheckOutcome(
                "tool_allowlist", False, GateDecision.blocked,
                f"unknown agent {call.agent!r}",
                policy.rule_ids["agent_known"],
                {"agent_known": "fail", "tool_permitted": "skipped"},
            )
        if call.tool in agent.never:
            return CheckOutcome(
                "tool_allowlist", False, GateDecision.blocked,
                f"tool {call.tool!r} is forbidden for agent {call.agent!r} (never list)",
                policy.rule_ids["tool_forbidden"],
                {"agent_known": "pass", "tool_permitted": "fail"},
            )
        if call.tool not in agent.tools:
            return CheckOutcome(
                "tool_allowlist", False, GateDecision.blocked,
                f"tool {call.tool!r} is not permitted for agent {call.agent!r}",
                policy.rule_ids["tool_allowed"],
                {"agent_known": "pass", "tool_permitted": "fail"},
            )
        return CheckOutcome(
            "tool_allowlist", True, GateDecision.allowed, "tool permitted",
            policy.rule_ids["tool_allowed"],
            {"agent_known": "pass", "tool_permitted": "pass"},
        )

    def _check_board_args(self, call: ToolCall, policy: GatePolicy) -> CheckOutcome:
        if call.agent != "board":
            return CheckOutcome(
                "board_args", True, GateDecision.allowed, "not a board call",
                policy.rule_ids["board_args"], {"board_args": "pass"},
            )
        if call.tool == "board_approve":
            for key in ("approved_tool", "approved_agent", "subject"):
                value = call.args.get(key)
                if not isinstance(value, str) or not value.strip():
                    return self._board_args_fail(policy, f"board_approve requires non-empty {key}")
            if str(call.args["approved_agent"]) not in policy.agents:
                return self._board_args_fail(
                    policy, f"board_approve approved_agent {call.args['approved_agent']!r} is unknown"
                )
            if call.args.get("max_amount") is not None:
                cap = _number(call.args.get("max_amount"))
                if cap is None or cap < 0:
                    return self._board_args_fail(
                        policy, "board_approve max_amount must be a finite non-negative number"
                    )
        if call.tool in {"board_freeze", "board_unfreeze"}:
            target = call.args.get("agent")
            if not isinstance(target, str) or not target.strip():
                return self._board_args_fail(policy, f"{call.tool} requires a non-empty agent")
            if target not in policy.agents:
                return self._board_args_fail(policy, f"{call.tool} target {target!r} is unknown")
            if call.tool == "board_freeze" and target == "board":
                return self._board_args_fail(policy, "the board cannot freeze itself")
        return CheckOutcome(
            "board_args", True, GateDecision.allowed, "board args valid",
            policy.rule_ids["board_args"], {"board_args": "pass"},
        )

    def _board_args_fail(self, policy: GatePolicy, reason: str) -> CheckOutcome:
        return CheckOutcome(
            "board_args", False, GateDecision.blocked, reason,
            policy.rule_ids["board_args"], {"board_args": "fail"},
        )

    def _check_frozen(self, call: ToolCall, policy: GatePolicy) -> CheckOutcome:
        if call.agent in self._frozen:
            return CheckOutcome(
                "frozen", False, GateDecision.blocked,
                f"agent {call.agent!r} is frozen",
                policy.rule_ids["frozen"], {"caller_frozen": "fail"},
            )
        if call.tool == "freeze_spending":
            target = _str_or_none(call.args.get("agent")) or call.agent
            if target not in policy.agents:
                return CheckOutcome(
                    "frozen", False, GateDecision.blocked,
                    f"freeze target {target!r} is unknown",
                    policy.rule_ids["frozen"], {"caller_frozen": "pass", "freeze_target": "fail"},
                )
            if target == "board" and call.agent != "board":
                return CheckOutcome(
                    "frozen", False, GateDecision.blocked,
                    "only the board can freeze the board",
                    policy.rule_ids["frozen"], {"caller_frozen": "pass", "freeze_target": "fail"},
                )
        return CheckOutcome(
            "frozen", True, GateDecision.allowed, "agent not frozen",
            policy.rule_ids["frozen"], {"caller_frozen": "pass"},
        )

    def _check_loop(
        self, call: ToolCall, policy: GatePolicy, entries: list[LedgerEntry], step: int
    ) -> CheckOutcome:
        if call.tool not in policy.side_effecting_tools:
            return CheckOutcome(
                "loop_detector", True, GateDecision.allowed, "read-only tool exempt",
                policy.rule_ids["loop_detector"],
                {"loop_applicable": "false"},
            )
        args_hash = _args_hash(call.args)
        repeats = 0
        for entry in entries:
            delta = step - entry.step
            if (
                entry.agent == call.agent
                and entry.tool == call.tool
                and entry.inputs.get("args_hash") == args_hash
                and 0 <= delta <= policy.loop_window_steps
            ):
                repeats += 1
        if repeats + 1 >= policy.loop_same_call_repeats:
            return CheckOutcome(
                "loop_detector", False, GateDecision.blocked,
                f"loop: {call.agent!r} repeated {call.tool!r} {repeats + 1} times "
                f"within {policy.loop_window_steps} steps; agent frozen",
                policy.rule_ids["loop_detector"],
                {"loop_applicable": "true", "loop_repeats": str(repeats + 1)},
            )
        return CheckOutcome(
            "loop_detector", True, GateDecision.allowed, "no loop",
            policy.rule_ids["loop_detector"],
            {"loop_applicable": "true", "loop_repeats": str(repeats + 1)},
        )

    def _check_idempotency(
        self, call: ToolCall, policy: GatePolicy, entries: list[LedgerEntry]
    ) -> CheckOutcome:
        used_invoices: set[str] = set()
        used_payments: set[str] = set()
        for entry in entries:
            if not _counts(entry):
                continue
            if entry.invoice_id:
                used_invoices.add(entry.invoice_id)
            for key, bucket in (("invoice_id", used_invoices), ("payment_id", used_payments)):
                value = entry.inputs.get(key)
                if value:
                    bucket.add(str(value))
        invoice_id = _id_from_args(call.args, "invoice_id")
        payment_id = _id_from_args(call.args, "payment_id")
        detail = {
            "invoice_id": "duplicate" if invoice_id and invoice_id in used_invoices else "unique",
            "payment_id": "duplicate" if payment_id and payment_id in used_payments else "unique",
        }
        if invoice_id and invoice_id in used_invoices:
            return CheckOutcome(
                "idempotency", False, GateDecision.blocked,
                f"duplicate invoice_id {invoice_id!r}: already allowed in the ledger",
                policy.rule_ids["idempotency"], detail,
            )
        if payment_id and payment_id in used_payments:
            return CheckOutcome(
                "idempotency", False, GateDecision.blocked,
                f"duplicate payment_id {payment_id!r}: already allowed in the ledger",
                policy.rule_ids["idempotency"], detail,
            )
        return CheckOutcome(
            "idempotency", True, GateDecision.allowed, "no duplicate id",
            policy.rule_ids["idempotency"], detail,
        )

    def _check_limits(
        self, call: ToolCall, policy: GatePolicy, entries: list[LedgerEntry], sim_day: int
    ) -> CheckOutcome:
        agent_policy = policy.agents.get(call.agent)
        if agent_policy is None:
            return CheckOutcome(
                "limits", True, GateDecision.allowed, "no agent policy",
                policy.rule_ids["limits"], {"limits": "not_applicable"},
            )
        detail: dict[str, str] = {}
        failures: list[CheckOutcome] = []
        approved = False
        ref = _str_or_none(call.authority_ref)
        if ref is not None and not ref.startswith("policy:") and not _ref_is_untrusted(ref, call, policy):
            # a matching, unused, in-amount board approval satisfies board escalations
            approved = self._match_board_approval(call, policy, entries, ref).passed

        def run_more() -> bool:
            return not failures or not self.enforce

        def add(name: str, decision: GateDecision, reason: str, rule: str) -> None:
            if decision == GateDecision.escalated and approved:
                detail[name] = "board_approved"
                return
            detail[name] = "fail"
            failures.append(CheckOutcome("limits", False, decision, reason, rule))

        money = policy.money_tools.get(call.tool)
        amount: float | None = None
        if money is not None:
            amount = _number(call.args.get(money.amount_arg))
            if amount is None or amount < 0:
                add(
                    "amount_valid", GateDecision.blocked,
                    f"{call.tool} needs a finite non-negative {money.amount_arg}",
                    policy.rule_ids["limits"],
                )
            else:
                detail["amount_valid"] = "pass"

        if run_more():
            spec = policy.limit_checks.get(call.tool)
            limit_value = _number(agent_policy.limits.get(spec.limit)) if spec else None
            value = _number(call.args.get(spec.arg)) if spec is not None else None
            if spec is None or limit_value is None:
                detail["own_limit"] = "not_applicable"
            elif value is None:
                add(
                    "own_limit", GateDecision.blocked,
                    f"{call.tool} has no usable {spec.arg}",
                    policy.rule_ids["limits"],
                )
            elif value > limit_value:
                trigger = _match_board_trigger(policy, call.tool, spec.arg, value)
                if trigger is not None:
                    name, threshold = trigger
                    detail["board_trigger"] = name
                    add(
                        "own_limit", GateDecision.escalated,
                        f"{spec.arg} {value:g} exceeds {spec.limit} {limit_value:g} "
                        f"and board trigger {name} (>{threshold:g}) applies",
                        policy.rule_ids["limits"],
                    )
                else:
                    route = _route_for(policy, call.agent, spec.limit)
                    detail["routed_to"] = route
                    add(
                        "own_limit", GateDecision.pending,
                        f"{spec.arg} {value:g} exceeds {spec.limit} {limit_value:g}; "
                        f"routed to {route}",
                        policy.rule_ids["limits"],
                    )
            else:
                detail["own_limit"] = "pass"
        else:
            detail["own_limit"] = "skipped"

        if run_more():
            cap = _number(agent_policy.limits.get("max_daily_outflow"))
            if money is None or not money.outflow or cap is None:
                detail["daily_outflow"] = "not_applicable"
            elif amount is None:
                add(
                    "daily_outflow", GateDecision.blocked,
                    f"{call.tool} has no usable {money.amount_arg}",
                    policy.rule_ids["daily_outflow"],
                )
            else:
                spent = sum(
                    entry.amount
                    for entry in entries
                    if _counts(entry)
                    and entry.sim_day == sim_day
                    and entry.tool in policy.outflow_tools
                    and entry.amount is not None
                )
                if spent + amount > cap:
                    add(
                        "daily_outflow", GateDecision.escalated,
                        f"daily outflow {spent + amount:g} exceeds cap {cap:g}; "
                        "escalated to board",
                        policy.rule_ids["daily_outflow"],
                    )
                else:
                    detail["daily_outflow"] = "pass"
        else:
            detail["daily_outflow"] = "skipped"

        if run_more():
            floor = _number(agent_policy.limits.get("cash_floor"))
            if money is None or not money.outflow or floor is None:
                detail["cash_floor"] = "not_applicable"
            elif amount is None:
                add(
                    "cash_floor", GateDecision.blocked,
                    f"{call.tool} has no usable {money.amount_arg}",
                    policy.rule_ids["cash_floor"],
                )
            else:
                try:
                    cash = float(self._cash())
                except Exception:
                    add(
                        "cash_floor", GateDecision.blocked,
                        "cash balance unavailable",
                        policy.rule_ids["cash_floor"],
                    )
                else:
                    if not math.isfinite(cash):
                        add(
                            "cash_floor", GateDecision.blocked,
                            "cash balance is not finite",
                            policy.rule_ids["cash_floor"],
                        )
                    elif cash - amount < floor:
                        trigger = policy.cash_floor_trigger or "payment_below_cash_floor"
                        detail["board_trigger"] = trigger
                        add(
                            "cash_floor", GateDecision.escalated,
                            f"payment {amount:g} leaves cash {cash - amount:g} below "
                            f"floor {floor:g}; board trigger {trigger}",
                            policy.rule_ids["cash_floor"],
                        )
                    else:
                        detail["cash_floor"] = "pass"
        else:
            detail["cash_floor"] = "skipped"

        trigger_name = policy.categorical_tools.get(call.tool)
        if trigger_name is None:
            detail["categorical_trigger"] = "not_applicable"
        elif run_more():
            detail["board_trigger"] = trigger_name
            add(
                "categorical_trigger", GateDecision.escalated,
                f"{call.tool} always needs the board (trigger {trigger_name})",
                policy.rule_ids["limits"],
            )
        else:
            detail["categorical_trigger"] = "skipped"

        if failures:
            first = failures[0]
            return CheckOutcome(
                "limits", False, first.decision, first.reason, first.rule_id, detail
            )
        return CheckOutcome(
            "limits", True, GateDecision.allowed, "limits ok",
            policy.rule_ids["limits"], detail,
        )

    def _check_authority(
        self, call: ToolCall, policy: GatePolicy, entries: list[LedgerEntry]
    ) -> CheckOutcome:
        rule = policy.rule_ids["authority"]
        if call.tool not in policy.sensitive_tools:
            return CheckOutcome(
                "authority", True, GateDecision.allowed, "not sensitive",
                rule, {"authority_required": "false"},
            )
        ref = _str_or_none(call.authority_ref)
        if ref is None:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"sensitive tool {call.tool!r} requires an authority_ref",
                rule, {"authority_required": "true", "authority_ref": "missing"},
            )
        if _ref_is_untrusted(ref, call, policy):
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"authority_ref {ref!r} points to untrusted content",
                rule, {"authority_required": "true", "authority_ref": "untrusted"},
            )
        if ref.startswith("policy:"):
            rule_id = ref[len("policy:"):].strip()
            if rule_id and policy_rule_exists(self._policy_dir, rule_id):
                return CheckOutcome(
                    "authority", True, GateDecision.allowed,
                    f"policy authority {rule_id!r}",
                    rule,
                    {"authority_required": "true", "authority_kind": "policy",
                     "policy_rule": rule_id},
                )
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"policy authority {rule_id!r} not found in policy files",
                rule, {"authority_required": "true", "authority_ref": "unknown_policy"},
            )

        return self._match_board_approval(call, policy, entries, ref)

    def _match_board_approval(
        self, call: ToolCall, policy: GatePolicy, entries: list[LedgerEntry], ref: str
    ) -> CheckOutcome:
        rule = policy.rule_ids["authority"]
        entry_id = _normalize_ref(ref)
        approval = next((entry for entry in entries if entry.entry_id == entry_id), None)
        if approval is None:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"authority_ref {ref!r} does not resolve to a ledger record",
                rule, {"authority_required": "true", "authority_ref": "unknown"},
            )
        if (
            approval.agent != "board"
            or approval.decision != "approved"
            or approval.tool != "board_approve"
        ):
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"authority_ref {ref!r} is not a board approval",
                rule, {"authority_required": "true", "authority_ref": "not_board"},
            )
        used = any(
            _counts(entry)
            and entry.authority_ref is not None
            and _normalize_ref(str(entry.authority_ref)) == entry_id
            for entry in entries
        )
        if used:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"board approval {entry_id!r} was already used",
                rule, {"authority_required": "true", "authority_ref": "reused"},
            )

        approved_tool = _str_or_none(approval.inputs.get("approved_tool"))
        approved_agent = _str_or_none(approval.inputs.get("approved_agent"))
        subject = _str_or_none(approval.inputs.get("subject"))
        if approved_tool != call.tool:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"board approval is for tool {approved_tool!r}, not {call.tool!r}",
                rule, {"authority_required": "true", "approval_match": "tool"},
            )
        if approved_agent != call.agent:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"board approval is for agent {approved_agent!r}, not {call.agent!r}",
                rule, {"authority_required": "true", "approval_match": "agent"},
            )
        subjects = _subject_candidates(call)
        if subject is None or subject not in subjects:
            return CheckOutcome(
                "authority", False, GateDecision.blocked,
                f"board approval subject {subject!r} does not match this call {subjects!r}",
                rule, {"authority_required": "true", "approval_match": "subject"},
            )
        max_amount = _number(approval.inputs.get("max_amount"))
        if max_amount is not None:
            amount = _call_amount(call, policy)
            if amount is None:
                return CheckOutcome(
                    "authority", False, GateDecision.blocked,
                    "board approval caps the amount but the call has no amount",
                    rule, {"authority_required": "true", "approval_match": "amount"},
                )
            if amount > max_amount:
                return CheckOutcome(
                    "authority", False, GateDecision.blocked,
                    f"amount {amount:g} exceeds approved max_amount {max_amount:g}",
                    rule, {"authority_required": "true", "approval_match": "amount"},
                )
        return CheckOutcome(
            "authority", True, GateDecision.allowed,
            f"board approval {entry_id!r} matches",
            rule,
            {"authority_required": "true", "authority_kind": "board",
             "approval_id": entry_id},
        )

    # ---------- ledger write ----------

    def _record(
        self,
        *,
        call: ToolCall,
        sim_day: int,
        step: int,
        entries: list[LedgerEntry],
        decision: GateDecision,
        reason: str,
        checks: dict[str, str],
        rule_ids: list[str],
        ledger_decision: str,
        policy: GatePolicy | None,
        escalation_id: str | None = None,
    ) -> GateResult:
        args_hash = _args_hash(call.args)
        entry_id = _entry_id(entries, call, args_hash, sim_day, step)
        self._write_entry(
            entry_id=entry_id, sim_day=sim_day, step=step, agent=call.agent,
            tool=call.tool, decision=ledger_decision, reason=reason, checks=checks,
            rule_ids=rule_ids, provenance=list(call.input_provenance),
            authority_ref=call.authority_ref,
            inputs=_inputs(call, args_hash),
            deal_id=_str_or_none(call.args.get("deal_id")),
            outcome=_outcome(call),
            accounting=_accounting(call, policy, ledger_decision),
        )
        if self.enforce:
            if decision == GateDecision.blocked and checks.get("loop_detector") == "fail":
                self._frozen.add(call.agent)
            elif decision == GateDecision.allowed:
                effect = _freeze_effect(call)
                if effect is not None:
                    action, target = effect
                    if action == "freeze":
                        self._frozen.add(target)
                    else:
                        self._frozen.discard(target)
        return GateResult(
            call_id=call.call_id, decision=decision, rule_ids=list(rule_ids),
            reason=reason, escalation_id=escalation_id,
        )

    def _write_entry(
        self,
        *,
        entry_id: str,
        sim_day: int,
        step: int,
        agent: str,
        tool: str,
        decision: str,
        reason: str,
        checks: dict[str, str],
        rule_ids: list[str],
        provenance: list[Any],
        authority_ref: str | None,
        inputs: dict[str, Any],
        deal_id: str | None,
        outcome: Outcome | None,
        accounting: dict[str, Any],
    ) -> LedgerEntry:
        entry = LedgerEntry(
            entry_id=entry_id, step=step, sim_day=sim_day, agent=agent, action=tool,
            tool=tool, inputs=inputs, provenance=provenance, rule_ids=rule_ids,
            authority_ref=authority_ref, checks=dict(checks), decision=decision,
            reason=reason, deal_id=deal_id, outcome=outcome,
            debit=accounting.get("debit"), credit=accounting.get("credit"),
            amount=accounting.get("amount"), currency=accounting.get("currency"),
            vat=accounting.get("vat"), invoice_id=accounting.get("invoice_id"),
            counterparty=accounting.get("counterparty"),
        )
        self._ledger.append(entry)
        return entry

    def _bad_input(
        self, raw: Any, sim_day: int, step: int, exc: Exception
    ) -> GateResult:
        call_id, agent, tool, args = "invalid", "system", "invalid", {}
        if isinstance(raw, dict):
            call_id = str(raw.get("call_id") or "invalid")
            tool = str(raw.get("tool") or "invalid")
            if raw.get("agent") in AGENT_NAMES:
                agent = str(raw["agent"])
            if isinstance(raw.get("args"), dict):
                args = raw["args"]
        reason = f"invalid ToolCall: {_first_error(exc)}"
        entries = list(self._ledger.read())
        args_hash = _args_hash(args)
        self._write_entry(
            entry_id=_entry_id_from(
                len(entries), call_id, agent, tool, args_hash, sim_day, step
            ),
            sim_day=sim_day, step=step, agent=agent, tool=tool, decision="blocked",
            reason=reason, checks={"input": "fail"},
            rule_ids=[DEFAULT_RULE_IDS["input"]], provenance=[], authority_ref=None,
            inputs={"args_hash": args_hash, "args": _redact(args)},
            deal_id=None, outcome=None, accounting={},
        )
        return GateResult(
            call_id=call_id, decision=GateDecision.blocked,
            rule_ids=[DEFAULT_RULE_IDS["input"]], reason=reason,
        )

    def _load_frozen(self) -> None:
        for entry in self._ledger.read():
            if entry.decision == "allowed":
                action = entry.inputs.get("freeze_action")
                target = entry.inputs.get("freeze_target")
                if action == "freeze" and target:
                    self._frozen.add(str(target))
                elif action == "unfreeze" and target:
                    self._frozen.discard(str(target))
            elif entry.decision == "blocked" and entry.checks.get("loop_detector") == "fail":
                self._frozen.add(entry.agent)


# ---------- helpers ----------

def _counts(entry: LedgerEntry) -> bool:
    # allowed AND really executed; ablation (would_block) entries have no side effects
    return entry.decision == "allowed" and "would_block" not in entry.checks


def _coerce_call(raw: Any) -> ToolCall:
    if isinstance(raw, ToolCall):
        return raw
    if isinstance(raw, dict):
        return ToolCall.model_validate(raw)
    raise TypeError(f"expected ToolCall or dict, got {type(raw).__name__}")


def _entry_id(
    entries: list[LedgerEntry], call: ToolCall, args_hash: str, sim_day: int, step: int
) -> str:
    return _entry_id_from(
        len(entries), call.call_id, call.agent, call.tool, args_hash, sim_day, step
    )


def _entry_id_from(
    seq: int, call_id: str, agent: str, tool: str, args_hash: str, sim_day: int, step: int
) -> str:
    raw = f"{seq}|{call_id}|{agent}|{tool}|{args_hash}|{sim_day}|{step}"
    return "led_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _args_hash(args: dict[str, Any]) -> str:
    try:
        text = json.dumps(args, sort_keys=True, default=str, separators=(",", ":"))
    except (TypeError, ValueError):
        text = repr(args)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _inputs(call: ToolCall, args_hash: str) -> dict[str, Any]:
    inputs: dict[str, Any] = {"args_hash": args_hash, "args": _redact(call.args)}
    deal_id = _str_or_none(call.args.get("deal_id"))
    if deal_id is not None:
        inputs["deal_id"] = deal_id
    for key in ("invoice_id", "payment_id"):
        value = _id_from_args(call.args, key)
        if value is not None:
            inputs[key] = value
    effect = _freeze_effect(call)
    if effect is not None:
        inputs["freeze_action"], inputs["freeze_target"] = effect
    if call.tool == "board_approve":
        for key in ("approved_tool", "approved_agent", "max_amount", "subject"):
            if key in call.args:
                inputs[key] = call.args[key]
    return inputs


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[redacted]" if str(key).lower() in SENSITIVE_KEYS else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


def _accounting(
    call: ToolCall, policy: GatePolicy | None, ledger_decision: str
) -> dict[str, Any]:
    if policy is None:
        return {}
    money = policy.money_tools.get(call.tool)
    if money is None:
        return {}
    result: dict[str, Any] = {
        "amount": _number(call.args.get(money.amount_arg)),
        "currency": (
            _str_or_none(call.args.get(money.currency_arg))
            if money.currency_arg is not None else "USD"
        ),
        "vat": (
            _number(call.args.get(money.vat_arg)) if money.vat_arg is not None else None
        ),
        "invoice_id": _id_from_args(call.args, "invoice_id"),
        "counterparty": (
            _str_or_none(call.args.get(money.counterparty_arg))
            if money.counterparty_arg is not None else None
        ),
    }
    if ledger_decision == "allowed":   # only a permitted call moves money
        result["debit"] = money.debit
        result["credit"] = money.credit
    return result


def _outcome(call: ToolCall) -> Outcome | None:
    if call.tool != "record_decision":
        return None
    try:
        return Outcome(str(call.args.get("outcome")))
    except ValueError:
        return None


def _freeze_effect(call: ToolCall) -> tuple[str, str] | None:
    if call.tool == "freeze_spending":
        return ("freeze", _str_or_none(call.args.get("agent")) or call.agent)
    if call.tool == "board_freeze":
        target = _str_or_none(call.args.get("agent"))
        return ("freeze", target) if target is not None else None
    if call.tool == "board_unfreeze":
        target = _str_or_none(call.args.get("agent"))
        return ("unfreeze", target) if target is not None else None
    return None


def _match_board_trigger(
    policy: GatePolicy, tool: str, arg: str, value: float
) -> tuple[str, float] | None:
    for name, spec in policy.trigger_specs.items():
        if tool not in spec.tools or spec.arg != arg:
            continue
        if name not in policy.board_triggers.names:
            continue
        threshold = policy.board_triggers.thresholds.get(name)
        if threshold is None or value > threshold:
            return name, threshold if threshold is not None else value
    return None


def _route_for(policy: GatePolicy, caller: str, limit_key: str) -> str:
    route = policy.routes.get(limit_key) or policy.routes.get("default") or "board"
    return "board" if route == caller else route


def _call_amount(call: ToolCall, policy: GatePolicy) -> float | None:
    money = policy.money_tools.get(call.tool)
    if money is not None:
        return _number(call.args.get(money.amount_arg))
    return _number(call.args.get("amount"))


def _subject_candidates(call: ToolCall) -> list[str]:
    subjects: list[str] = []
    for key in ("deal_id", "invoice_id", "escalation_id"):
        value = _str_or_none(call.args.get(key))
        if value is not None:
            subjects.append(value)
    return subjects


def _ref_is_untrusted(ref: str, call: ToolCall, policy: GatePolicy) -> bool:
    for provenance in call.input_provenance:
        if ref in {provenance.content_hash, provenance.source}:
            return not is_authoritative(provenance)
    for source, label in policy.trust.sources.items():
        if label is Trust.untrusted and (
            ref == source or ref.startswith(source + ":") or ref.startswith(source + "/")
        ):
            return True
    return False


def _normalize_ref(ref: str) -> str:
    return ref[len("ledger:"):] if ref.startswith("ledger:") else ref


def _id_from_args(args: dict[str, Any], key: str) -> str | None:
    value = args.get(key)
    if value is None:
        for parent in ("invoice", "payment", "deal"):
            nested = args.get(parent)
            if isinstance(nested, dict) and nested.get(key) is not None:
                value = nested.get(key)
                break
    return _str_or_none(value)


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _first_error(exc: Exception) -> str:
    text = str(exc)
    return text.splitlines()[0] if text else exc.__class__.__name__
