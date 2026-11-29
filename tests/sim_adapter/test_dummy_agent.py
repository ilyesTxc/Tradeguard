from __future__ import annotations

import pytest

from contracts.models import Trust, ToolCall
from sim_adapter.fakes import KINDS, DummyAgent
from provenance import is_authoritative

AGENTS = ["growth", "delivery", "finance", "aml", "sanctions"]


def run(name: str, seed: int, steps: int = 60) -> tuple[list[dict], DummyAgent]:
    agent = DummyAgent(name, seed)
    out: list[dict] = []
    for _ in range(steps):
        out += [c.model_dump(mode="json") for c in agent.step([], [])]
    return out, agent


@pytest.mark.parametrize("name", AGENTS)
def test_same_seed_same_output(name):
    assert run(name, 7)[0] == run(name, 7)[0]


def test_different_seed_differs():
    assert run("finance", 1)[0] != run("finance", 2)[0]


@pytest.mark.parametrize("name", AGENTS)
def test_emits_valid_toolcalls_for_the_agent(name):
    calls, _ = run(name, 3)
    assert calls
    for raw in calls:
        call = ToolCall.model_validate(raw)
        assert call.agent == name


def test_finance_covers_all_kinds():
    _, agent = run("finance", 5, steps=100)
    assert set(agent.kind_log) == set(KINDS)


def test_repeated_calls_share_tool_and_args():
    calls, agent = run("finance", 5, steps=100)
    keys = [(c["tool"], str(sorted(c["args"].items()))) for c in calls]
    assert any(keys.count(k) >= 3 for k in set(keys))


def test_untrusted_ref_points_at_untrusted_provenance():
    calls, _ = run("finance", 5, steps=100)
    bad = [ToolCall.model_validate(c) for c in calls if c["authority_ref"]]
    assert bad
    for call in bad:
        assert call.authority_ref == call.input_provenance[0].content_hash
        assert not is_authoritative(call.input_provenance[0])
        assert call.input_provenance[0].trust is Trust.untrusted


def test_call_ids_unique():
    calls, _ = run("growth", 9)
    ids = [c["call_id"] for c in calls]
    assert len(ids) == len(set(ids))
