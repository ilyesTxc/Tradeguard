"""Read-only access to policy/*.yaml. Re-read on every call so limit changes apply immediately (AGENTS.md rule 5)."""
from __future__ import annotations

from typing import Any

import yaml

from contracts.paths import POLICY


def load(name: str) -> dict[str, Any]:
    return yaml.safe_load((POLICY / f"{name}.yaml").read_text(encoding="utf-8")) or {}


def authority(agent: str) -> dict[str, Any]:
    return load("authority").get(agent, {})


def allowed_tools(agent: str) -> list[str]:
    return list(authority(agent).get("tools", []))


def never_tools(agent: str) -> list[str]:
    return list(authority(agent).get("never", []))


def limit(agent: str, key: str) -> Any:
    return authority(agent).get("limits", {}).get(key)


def budgets() -> dict[str, Any]:
    return load("budgets")


def board_triggers() -> dict[str, Any]:
    return load("board_triggers")


def mandatory_trigger_names() -> set[str]:
    # always_board mixes bare names and {name: threshold} dicts
    names: set[str] = set()
    for item in board_triggers().get("always_board", []):
        names.update(item.keys() if isinstance(item, dict) else [item])
    return names


def board_threshold(name: str) -> float | None:
    for item in board_triggers().get("always_board", []):
        if isinstance(item, dict) and name in item:
            return float(item[name])
    return None
