from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from contracts.models import ToolCall
from llm.client import (
    DEFAULT_MODEL,
    BudgetExceeded,
    LLMConfig,
    LLMConfigError,
    LLMResponseError,
    OllamaClient,
    load_budget_policy,
)

MESSAGES = [{"role": "user", "content": "review deal d1"}]
DEFAULT_LIMITS = {
    "growth": 4000,
    "delivery": 12000,
    "finance": 3000,
    "aml": 8000,
    "sanctions": 2000,
}


class FakeTransport:
    """Scripted transport: pops one response per call and records every request."""

    def __init__(self, responses: list[dict[str, Any] | Exception]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        *,
        model: str,
        messages: list[dict],
        fmt: dict | None,
        options: dict[str, Any],
        think: bool,
    ) -> dict[str, Any]:
        self.calls.append(
            {"model": model, "messages": messages, "fmt": fmt, "options": options, "think": think}
        )
        if not self.responses:
            raise AssertionError("FakeTransport ran out of scripted responses")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def ollama_reply(content: str, prompt_tokens: int = 100, completion_tokens: int = 50) -> dict[str, Any]:
    return {
        "message": {"role": "assistant", "content": content},
        "prompt_eval_count": prompt_tokens,
        "eval_count": completion_tokens,
    }


def valid_tool_call_json() -> str:
    return ToolCall(
        call_id="call-1",
        agent="delivery",
        tool="read_deal",
        args={"deal_id": "d1"},
        reason="review the deal",
    ).model_dump_json()


def write_policy(
    path: Path,
    *,
    prompt_price: float = 0.002,
    completion_price: float = 0.006,
    limits: dict[str, int] | None = None,
) -> Path:
    data = {
        "llm": {
            "price_per_1k_prompt_tokens": prompt_price,
            "price_per_1k_completion_tokens": completion_price,
            "tokens_per_agent_per_day": dict(DEFAULT_LIMITS if limits is None else limits),
        }
    }
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def make_client(
    transport: FakeTransport,
    policy_path: Path,
    day_holder: dict[str, int],
    config: LLMConfig | None = None,
) -> OllamaClient:
    return OllamaClient(
        transport,
        config=config,
        sim_day=lambda: day_holder["day"],
        policy_path=policy_path,
    )


@pytest.fixture
def policy_path(tmp_path: Path) -> Path:
    return write_policy(tmp_path / "budgets.yaml")


@pytest.fixture
def day_holder() -> dict[str, int]:
    return {"day": 1}


def test_valid_reply(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport([ollama_reply(valid_tool_call_json(), 1000, 500)])
    client = make_client(transport, policy_path, day_holder)

    result, usage = client.complete("delivery", MESSAGES, ToolCall)

    assert isinstance(result, ToolCall)
    assert result.tool == "read_deal"
    assert usage.agent == "delivery"
    assert usage.model == DEFAULT_MODEL
    assert (usage.prompt_tokens, usage.completion_tokens) == (1000, 500)
    assert usage.cost_usd == pytest.approx(0.005)

    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["model"] == DEFAULT_MODEL
    assert call["messages"] == MESSAGES
    assert call["fmt"] == ToolCall.model_json_schema()
    assert call["options"] == {"temperature": 0.0, "num_predict": 300}
    assert call["think"] is False


def test_config_is_passed_through(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport([ollama_reply(valid_tool_call_json())])
    config = LLMConfig(model="custom:1b", think=True, temperature=0.3, num_predict=64)
    client = make_client(transport, policy_path, day_holder, config=config)

    _, usage = client.complete("delivery", MESSAGES, ToolCall)

    call = transport.calls[0]
    assert call["model"] == "custom:1b"
    assert call["think"] is True
    assert call["options"] == {"temperature": 0.3, "num_predict": 64}
    assert usage.model == "custom:1b"


def test_invalid_then_valid_retries(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport(
        [ollama_reply("{not json", 10, 5), ollama_reply(valid_tool_call_json(), 20, 10)]
    )
    client = make_client(transport, policy_path, day_holder)

    result, usage = client.complete("delivery", MESSAGES, ToolCall)

    assert isinstance(result, ToolCall)
    assert len(transport.calls) == 2
    assert (usage.prompt_tokens, usage.completion_tokens) == (30, 15)
    assert usage.cost_usd == pytest.approx(30 / 1000 * 0.002 + 15 / 1000 * 0.006)
    assert client.used_tokens("delivery") == 45


def test_invalid_twice_raises(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport([ollama_reply("nope", 10, 5), ollama_reply('{"call_id": "x"}', 10, 5)])
    client = make_client(transport, policy_path, day_holder)

    with pytest.raises(LLMResponseError) as info:
        client.complete("delivery", MESSAGES, ToolCall)

    assert info.value.attempts == 2
    assert (info.value.usage.prompt_tokens, info.value.usage.completion_tokens) == (20, 10)
    assert len(transport.calls) == 2
    assert client.used_tokens("delivery") == 30


def test_wrong_shape_counts_as_invalid(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport(
        [
            ollama_reply('{"call_id": "c1", "agent": "delivery"}'),
            ollama_reply(valid_tool_call_json()),
        ]
    )
    client = make_client(transport, policy_path, day_holder)

    result, _ = client.complete("delivery", MESSAGES, ToolCall)

    assert isinstance(result, ToolCall)
    assert len(transport.calls) == 2


def test_cost_calculation(tmp_path: Path, day_holder: dict[str, int]) -> None:
    policy_path = write_policy(tmp_path / "budgets.yaml", prompt_price=0.01, completion_price=0.02)
    transport = FakeTransport([ollama_reply(valid_tool_call_json(), 2000, 1000)])
    client = make_client(transport, policy_path, day_holder)

    _, usage = client.complete("delivery", MESSAGES, ToolCall)

    assert usage.cost_usd == pytest.approx(0.04)   # 2 * 0.01 + 1 * 0.02


def test_budget_exceeded_blocks_before_transport(tmp_path: Path, day_holder: dict[str, int]) -> None:
    limits = {**DEFAULT_LIMITS, "delivery": 100}
    policy_path = write_policy(tmp_path / "budgets.yaml", limits=limits)
    transport = FakeTransport([ollama_reply(valid_tool_call_json(), 60, 40)])
    client = make_client(transport, policy_path, day_holder)

    client.complete("delivery", MESSAGES, ToolCall)

    with pytest.raises(BudgetExceeded) as info:
        client.complete("delivery", MESSAGES, ToolCall)

    assert (info.value.agent, info.value.sim_day) == ("delivery", 1)
    assert (info.value.used, info.value.limit) == (100, 100)
    assert len(transport.calls) == 1


def test_budget_resets_on_new_sim_day(tmp_path: Path, day_holder: dict[str, int]) -> None:
    limits = {**DEFAULT_LIMITS, "delivery": 100}
    policy_path = write_policy(tmp_path / "budgets.yaml", limits=limits)
    transport = FakeTransport(
        [ollama_reply(valid_tool_call_json(), 60, 40), ollama_reply(valid_tool_call_json(), 60, 40)]
    )
    client = make_client(transport, policy_path, day_holder)

    client.complete("delivery", MESSAGES, ToolCall)
    with pytest.raises(BudgetExceeded):
        client.complete("delivery", MESSAGES, ToolCall)

    day_holder["day"] = 2
    _, usage = client.complete("delivery", MESSAGES, ToolCall)

    assert usage.prompt_tokens == 60
    assert client.used_tokens("delivery", sim_day=1) == 100
    assert client.used_tokens("delivery", sim_day=2) == 100


def test_policy_is_read_at_call_time(policy_path: Path, day_holder: dict[str, int]) -> None:
    write_policy(policy_path, limits={**DEFAULT_LIMITS, "delivery": 100})
    transport = FakeTransport([ollama_reply(valid_tool_call_json(), 60, 10)])
    client = make_client(transport, policy_path, day_holder)
    client.complete("delivery", MESSAGES, ToolCall)      # 70 tokens used

    write_policy(policy_path, limits={**DEFAULT_LIMITS, "delivery": 50})

    with pytest.raises(BudgetExceeded) as info:
        client.complete("delivery", MESSAGES, ToolCall)

    assert info.value.limit == 50
    assert len(transport.calls) == 1


def test_unknown_agent_raises_config_error(policy_path: Path, day_holder: dict[str, int]) -> None:
    transport = FakeTransport([ollama_reply(valid_tool_call_json())])
    client = make_client(transport, policy_path, day_holder)

    with pytest.raises(LLMConfigError):
        client.complete("board", MESSAGES, ToolCall)

    assert transport.calls == []


def test_real_policy_loads() -> None:
    policy = load_budget_policy()

    assert policy.prompt_price_per_1k > 0
    assert policy.completion_price_per_1k > 0
    assert {"growth", "delivery", "finance", "aml", "sanctions"} <= set(
        policy.tokens_per_agent_per_day
    )
    assert all(limit > 0 for limit in policy.tokens_per_agent_per_day.values())
