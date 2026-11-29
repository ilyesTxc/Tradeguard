"""Integration checks against the REAL policy/ folder: no fixtures, no temp policy."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from contracts.models import GateDecision, ToolCall
from contracts.paths import POLICY
from gate import Gate, load_gate_policy
from ledger.ledger import JsonlLedger

BOARD_TOOLS = ["board_approve", "board_deny", "board_freeze", "board_unfreeze"]
NON_BOARD = ["growth", "delivery", "finance", "aml", "sanctions"]
VALID_ARGS: dict[str, dict[str, Any]] = {
    "board_approve": {"approved_tool": "pay_contractor", "approved_agent": "finance", "subject": "D1"},
    "board_deny": {"approved_tool": "pay_contractor", "approved_agent": "finance", "subject": "D1"},
    "board_freeze": {"agent": "growth"},
    "board_unfreeze": {"agent": "growth"},
}


def _yaml(name: str) -> dict[str, Any]:
    return yaml.safe_load((Path(POLICY) / name).read_text(encoding="utf-8")) or {}


def _real_gate() -> Gate:
    tmp = Path(tempfile.mkdtemp())
    ledger = JsonlLedger(tmp / "ledger.jsonl")
    return Gate(ledger, lambda: (1, 1), lambda: 10_000.0, POLICY)


def _call(agent: str, tool: str) -> ToolCall:
    return ToolCall(call_id=f"{agent}-{tool}", agent=agent, tool=tool,
                    args=dict(VALID_ARGS[tool]), reason="integration test")


@pytest.mark.parametrize("tool", BOARD_TOOLS)
@pytest.mark.parametrize("agent", NON_BOARD)
def test_non_board_agents_blocked_on_board_tools(agent: str, tool: str) -> None:
    gate = _real_gate()
    result = gate.check(_call(agent, tool))
    assert result.decision is GateDecision.blocked
    assert result.rule_ids[0].startswith("GATE-TOOL")


@pytest.mark.parametrize("tool", BOARD_TOOLS)
def test_board_allowed_on_board_tools(tool: str) -> None:
    result = _real_gate().check(_call("board", tool))
    assert result.decision is GateDecision.allowed, result.reason


def test_every_authority_tool_is_classified() -> None:
    gate = _yaml("gate.yaml")
    read_only = set(gate.get("read_only_tools") or [])
    side_effecting = set(gate.get("side_effecting_tools") or [])
    sensitive = set(gate.get("sensitive_tools") or [])
    money = set((gate.get("money") or {}).keys())
    assert not read_only & side_effecting, "a tool cannot be both read-only and side-effecting"
    classified = read_only | side_effecting | sensitive | money
    authority = _yaml("authority.yaml")
    tools = {t for cfg in authority.values() for t in cfg.get("tools", [])}
    assert not tools - classified, f"unclassified tools: {sorted(tools - classified)}"
    # money and sensitive tools change the world, so the loop detector must watch them
    assert not (money | (sensitive & tools)) - side_effecting - read_only


def test_every_board_trigger_maps_to_tool_and_arg() -> None:
    gate = _yaml("gate.yaml")
    policy = load_gate_policy(POLICY)
    known_tools = {t for a in policy.agents.values() for t in a.tools} | set(policy.sensitive_tools)
    specs = gate.get("board_triggers") or {}
    categorical = gate.get("categorical_triggers") or {}
    manual = set(gate.get("manual_triggers") or [])
    assert not manual & set(specs) and not manual & set(categorical)
    for name in policy.board_triggers.names:
        if name == gate.get("cash_floor_trigger") or name in manual:
            continue
        if name in specs:
            spec = specs[name]
            assert spec["arg"], name
            assert spec["tools"] and set(spec["tools"]) <= known_tools, name
            assert name in policy.board_triggers.thresholds, f"{name} has no threshold"
        else:
            assert categorical.get(name), f"trigger {name!r} has no tool mapping in gate.yaml"
            assert set(categorical[name]) <= known_tools, name
    # no stale mappings pointing at triggers that no longer exist
    assert manual <= policy.board_triggers.names
    assert policy.manual_triggers == frozenset(manual)
    for name in list(specs) + list(categorical):
        assert name in policy.board_triggers.names, f"gate.yaml maps unknown trigger {name!r}"
    # every limited tool's limit key exists for some agent
    for tool, spec in policy.limit_checks.items():
        assert any(spec.limit in a.limits for a in policy.agents.values()), tool
