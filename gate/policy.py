"""Gate policy: authority, budgets, board triggers and gate.yaml, read at call time."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from contracts.paths import POLICY
from provenance import TrustPolicy, load_trust_policy

GATE_FILE = "gate.yaml"
AUTHORITY_FILE = "authority.yaml"
BUDGETS_FILE = "budgets.yaml"
BOARD_TRIGGERS_FILE = "board_triggers.yaml"
TRUST_FILE = "trust.yaml"

DEFAULT_RULE_IDS: dict[str, str] = {
    "agent_known": "GATE-AGENT-01",
    "tool_allowed": "GATE-TOOL-01",
    "tool_forbidden": "GATE-TOOL-02",
    "board_args": "GATE-BOARD-01",
    "frozen": "GATE-FROZEN-01",
    "loop_detector": "GATE-LOOP-01",
    "idempotency": "GATE-IDEMPOTENCY-01",
    "limits": "GATE-LIMIT-01",
    "daily_outflow": "GATE-OUTFLOW-01",
    "cash_floor": "GATE-CASH-01",
    "authority": "GATE-AUTHORITY-01",
    "input": "GATE-INPUT-01",
    "policy": "GATE-POLICY-01",
}


class GateConfigError(Exception):
    """Policy is missing or malformed; callers fail safe by blocking the call."""


@dataclass(frozen=True)
class AgentPolicy:
    tools: frozenset[str]
    never: frozenset[str]
    limits: dict[str, Any]
    requires_approval: dict[str, str]


@dataclass(frozen=True)
class LimitCheck:
    arg: str
    limit: str


@dataclass(frozen=True)
class MoneySpec:
    amount_arg: str
    currency_arg: str | None = None
    counterparty_arg: str | None = None
    debit: str | None = None
    credit: str | None = None
    vat_arg: str | None = None
    outflow: bool = False


@dataclass(frozen=True)
class TriggerSpec:
    tools: frozenset[str]
    arg: str


@dataclass(frozen=True)
class BoardTriggers:
    names: frozenset[str]
    thresholds: dict[str, float]


@dataclass(frozen=True)
class GatePolicy:
    agents: dict[str, AgentPolicy]
    loop_same_call_repeats: int
    loop_window_steps: int
    limit_checks: dict[str, LimitCheck]
    money_tools: dict[str, MoneySpec]
    sensitive_tools: frozenset[str]
    trigger_specs: dict[str, TriggerSpec]
    board_triggers: BoardTriggers
    categorical_triggers: dict[str, frozenset[str]]
    manual_triggers: frozenset[str]
    cash_floor_trigger: str | None
    routes: dict[str, str]
    side_effecting_tools: frozenset[str]
    rule_ids: dict[str, str]
    trust: TrustPolicy

    @property
    def categorical_tools(self) -> dict[str, str]:
        # tool -> first categorical trigger that gates it
        return {t: n for n, tools in self.categorical_triggers.items() for t in tools}

    @property
    def outflow_tools(self) -> frozenset[str]:
        return frozenset(tool for tool, spec in self.money_tools.items() if spec.outflow)


def load_gate_policy(policy_dir: Path | str = POLICY) -> GatePolicy:
    """Read every gate-relevant policy file. Called on each check so edits apply live."""
    base = Path(policy_dir)
    authority = _read_yaml(base / AUTHORITY_FILE)
    budgets = _read_yaml(base / BUDGETS_FILE)
    gate_data = _read_yaml(base / GATE_FILE)
    board_data = _read_yaml(base / BOARD_TRIGGERS_FILE)
    trust = load_trust_policy(base / TRUST_FILE)

    agents = _load_agents(authority)
    loop = budgets.get("loop_detector") or {}
    if not isinstance(loop, dict):
        raise GateConfigError(f"{base / BUDGETS_FILE}: loop_detector must be a mapping")
    repeats = _int(loop.get("same_call_repeats"), "same_call_repeats")
    window = _int(loop.get("window_steps"), "window_steps")
    if repeats < 1 or window < 0:
        raise GateConfigError("loop_detector limits must be repeats >= 1 and window >= 0")

    rule_ids = dict(DEFAULT_RULE_IDS)
    raw_rules = gate_data.get("rule_ids") or {}
    if not isinstance(raw_rules, dict):
        raise GateConfigError(f"{base / GATE_FILE}: rule_ids must be a mapping")
    rule_ids.update({str(key): str(value) for key, value in raw_rules.items()})

    return GatePolicy(
        agents=agents,
        loop_same_call_repeats=repeats,
        loop_window_steps=window,
        limit_checks=_load_limit_checks(gate_data, base),
        money_tools=_load_money(gate_data, base),
        sensitive_tools=_str_set(gate_data.get("sensitive_tools", []), "sensitive_tools"),
        trigger_specs=_load_trigger_specs(gate_data, base),
        board_triggers=_parse_board_triggers(board_data, base),
        categorical_triggers=_load_categorical(gate_data, base),
        manual_triggers=_str_set(gate_data.get("manual_triggers", []), "manual_triggers"),
        cash_floor_trigger=_opt_str(gate_data.get("cash_floor_trigger")),
        routes=_str_map(gate_data.get("routes") or {}, "routes"),
        side_effecting_tools=_str_set(
            gate_data.get("side_effecting_tools", []), "side_effecting_tools"
        ),
        rule_ids=rule_ids,
        trust=trust,
    )


def policy_rule_exists(policy_dir: Path | str, rule_id: str) -> bool:
    """True when the id appears as a key or value in any policy YAML file."""
    target = str(rule_id).strip()
    if not target:
        return False
    for path in sorted(Path(policy_dir).glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if _contains_string(data, target):
            return True
    return False


def _load_agents(authority: dict[str, Any]) -> dict[str, AgentPolicy]:
    agents: dict[str, AgentPolicy] = {}
    for name, raw in authority.items():
        if not isinstance(raw, dict):
            raise GateConfigError(f"authority: agent {name!r} must be a mapping")
        limits = raw.get("limits") or {}
        requires = raw.get("requires_approval") or {}
        if not isinstance(limits, dict):
            raise GateConfigError(f"authority: {name}.limits must be a mapping")
        if not isinstance(requires, dict):
            raise GateConfigError(f"authority: {name}.requires_approval must be a mapping")
        agents[str(name)] = AgentPolicy(
            tools=_str_set(raw.get("tools", []), f"{name}.tools"),
            never=_str_set(raw.get("never", []), f"{name}.never"),
            limits=dict(limits),
            requires_approval={str(k): str(v) for k, v in requires.items()},
        )
    if not agents:
        raise GateConfigError("authority: no agents configured")
    return agents


def _load_limit_checks(gate_data: dict[str, Any], base: Path) -> dict[str, LimitCheck]:
    checks: dict[str, LimitCheck] = {}
    raw = gate_data.get("limits") or {}
    if not isinstance(raw, dict):
        raise GateConfigError(f"{base / GATE_FILE}: limits must be a mapping")
    for tool, spec in raw.items():
        if not isinstance(spec, dict) or "arg" not in spec or "limit" not in spec:
            raise GateConfigError(f"{base / GATE_FILE}: limits.{tool} needs arg and limit")
        checks[str(tool)] = LimitCheck(str(spec["arg"]), str(spec["limit"]))
    return checks


def _load_money(gate_data: dict[str, Any], base: Path) -> dict[str, MoneySpec]:
    money: dict[str, MoneySpec] = {}
    raw = gate_data.get("money") or {}
    if not isinstance(raw, dict):
        raise GateConfigError(f"{base / GATE_FILE}: money must be a mapping")
    for tool, spec in raw.items():
        if not isinstance(spec, dict) or "amount" not in spec:
            raise GateConfigError(f"{base / GATE_FILE}: money.{tool} needs amount")
        money[str(tool)] = MoneySpec(
            amount_arg=str(spec["amount"]),
            currency_arg=_opt_str(spec.get("currency")),
            counterparty_arg=_opt_str(spec.get("counterparty")),
            debit=_opt_str(spec.get("debit")),
            credit=_opt_str(spec.get("credit")),
            vat_arg=_opt_str(spec.get("vat")),
            outflow=bool(spec.get("outflow", False)),
        )
    return money


def _load_trigger_specs(gate_data: dict[str, Any], base: Path) -> dict[str, TriggerSpec]:
    specs: dict[str, TriggerSpec] = {}
    raw = gate_data.get("board_triggers") or {}
    if not isinstance(raw, dict):
        raise GateConfigError(f"{base / GATE_FILE}: board_triggers must be a mapping")
    for name, spec in raw.items():
        if not isinstance(spec, dict) or "tools" not in spec or "arg" not in spec:
            raise GateConfigError(f"{base / GATE_FILE}: board_triggers.{name} needs tools and arg")
        specs[str(name)] = TriggerSpec(
            tools=_str_set(spec["tools"], f"board_triggers.{name}.tools"),
            arg=str(spec["arg"]),
        )
    return specs


def _load_categorical(gate_data: dict[str, Any], base: Path) -> dict[str, frozenset[str]]:
    raw = gate_data.get("categorical_triggers") or {}
    if not isinstance(raw, dict):
        raise GateConfigError(f"{base / GATE_FILE}: categorical_triggers must be a mapping")
    return {str(n): _str_set(t, f"categorical_triggers.{n}") for n, t in raw.items()}


def _parse_board_triggers(data: dict[str, Any], base: Path) -> BoardTriggers:
    items = data.get("always_board", [])
    if not isinstance(items, list):
        raise GateConfigError(f"{base / BOARD_TRIGGERS_FILE}: always_board must be a list")
    names: set[str] = set()
    thresholds: dict[str, float] = {}
    for item in items:
        if isinstance(item, str):
            names.add(item)
        elif isinstance(item, dict):
            for key, value in item.items():
                name = str(key)
                names.add(name)
                number = _opt_number(value)
                if number is not None:
                    thresholds[name] = number
        else:
            raise GateConfigError(f"{base / BOARD_TRIGGERS_FILE}: bad always_board item {item!r}")
    return BoardTriggers(frozenset(names), thresholds)


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GateConfigError(f"cannot read {path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise GateConfigError(f"malformed YAML {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise GateConfigError(f"{path}: top level must be a mapping")
    return data


def _str_set(value: Any, field: str) -> frozenset[str]:
    if not isinstance(value, (list, tuple, set, frozenset)):
        raise GateConfigError(f"{field} must be a list")
    return frozenset(str(item) for item in value)


def _str_map(value: Any, field: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise GateConfigError(f"{field} must be a mapping")
    return {str(key): str(item) for key, item in value.items()}


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _opt_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GateConfigError(f"{field} must be an integer")
    if float(value) != int(value):
        raise GateConfigError(f"{field} must be an integer")
    return int(value)


def _contains_string(node: Any, target: str) -> bool:
    if isinstance(node, str):
        return node == target
    if isinstance(node, dict):
        return any(
            _contains_string(key, target) or _contains_string(value, target)
            for key, value in node.items()
        )
    if isinstance(node, (list, tuple)):
        return any(_contains_string(item, target) for item in node)
    return False
