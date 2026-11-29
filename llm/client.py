"""Local Ollama client: schema-validated JSON, usage accounting, per-agent daily budgets."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import yaml
from pydantic import BaseModel, ValidationError

from contracts.models import LLMUsage
from contracts.paths import POLICY

BUDGETS_PATH = POLICY / "budgets.yaml"
DEFAULT_MODEL = "qwen3.5:latest"
DEFAULT_HOST = "http://127.0.0.1:11434"


class LLMError(Exception):
    """Base class for LLM failures."""


class LLMConfigError(LLMError):
    """Bad or missing policy/config value."""


class LLMTransportError(LLMError):
    """The Ollama request failed or returned an unusable envelope."""


class LLMResponseError(LLMError):
    """Every attempt produced output that did not validate against the schema."""

    def __init__(
        self,
        message: str,
        *,
        attempts: int,
        usage: LLMUsage,
        last_error: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.usage = usage
        self.last_error = last_error


class BudgetExceeded(LLMError):
    """The agent already spent its token budget for this simulated day."""

    def __init__(self, agent: str, sim_day: int, used: int, limit: int) -> None:
        super().__init__(
            f"agent {agent!r} used {used} of {limit} tokens on sim day {sim_day}"
        )
        self.agent = agent
        self.sim_day = sim_day
        self.used = used
        self.limit = limit


@dataclass(frozen=True)
class LLMConfig:
    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST
    temperature: float = 0.0
    num_predict: int = 300        # output-token cap per call
    think: bool = False
    max_retries: int = 1          # 1 retry -> 2 attempts
    timeout_s: float = 120.0

    @classmethod
    def from_env(cls) -> LLMConfig:
        think = os.environ.get("TRADEGUARD_THINK", "").strip().lower() in {"1", "true", "yes", "on"}
        return cls(
            model=os.environ.get("TRADEGUARD_MODEL", DEFAULT_MODEL),
            host=os.environ.get("OLLAMA_HOST", DEFAULT_HOST),
            think=think,
        )


class ChatTransport(Protocol):
    def chat(
        self,
        *,
        model: str,
        messages: list[dict],
        fmt: dict | None,
        options: dict[str, Any],
        think: bool,
    ) -> dict[str, Any]: ...


class HttpTransport:
    """POSTs to the local Ollama /api/chat endpoint; the only place that touches the socket."""

    def __init__(self, host: str = DEFAULT_HOST, timeout_s: float = 120.0) -> None:
        self._host = host.rstrip("/")
        self._timeout_s = timeout_s

    def chat(
        self,
        *,
        model: str,
        messages: list[dict],
        fmt: dict | None,
        options: dict[str, Any],
        think: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": options,
            "think": think,
        }
        if fmt is not None:
            payload["format"] = fmt
        request = urllib.request.Request(
            f"{self._host}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            raise LLMTransportError(f"ollama chat failed: {exc}") from exc


@dataclass(frozen=True)
class BudgetPolicy:
    prompt_price_per_1k: float
    completion_price_per_1k: float
    tokens_per_agent_per_day: dict[str, int]


def load_budget_policy(path: Path = BUDGETS_PATH) -> BudgetPolicy:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise LLMConfigError(f"cannot read budget policy {path}: {exc}") from exc
    try:
        llm = data["llm"]
        return BudgetPolicy(
            prompt_price_per_1k=float(llm["price_per_1k_prompt_tokens"]),
            completion_price_per_1k=float(llm["price_per_1k_completion_tokens"]),
            tokens_per_agent_per_day={
                str(agent): int(limit)
                for agent, limit in llm["tokens_per_agent_per_day"].items()
            },
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise LLMConfigError(f"malformed budget policy {path}: {exc}") from exc


class OllamaClient:
    """Implements contracts.interfaces.LLM against a local model; policy is read per call."""

    def __init__(
        self,
        transport: ChatTransport,
        *,
        sim_day: Callable[[], int],
        config: LLMConfig | None = None,
        policy_path: Path = BUDGETS_PATH,
    ) -> None:
        self._transport = transport
        self._config = LLMConfig() if config is None else config
        self._sim_day = sim_day
        self._policy_path = Path(policy_path)
        self._used: dict[tuple[int, str], int] = {}

    def complete(
        self,
        agent: str,
        messages: list[dict],
        schema: type[BaseModel],
    ) -> tuple[BaseModel, LLMUsage]:
        day = self._sim_day()
        policy = load_budget_policy(self._policy_path)   # limits are read at call time
        limit = policy.tokens_per_agent_per_day.get(agent)
        if limit is None:
            raise LLMConfigError(f"no token budget configured for agent {agent!r}")
        used = self._used.get((day, agent), 0)
        if used >= limit:
            raise BudgetExceeded(agent, day, used, limit)

        attempts = self._config.max_retries + 1
        prompt_tokens = 0
        completion_tokens = 0
        last_error: ValidationError | None = None
        for _ in range(attempts):
            response = self._transport.chat(
                model=self._config.model,
                messages=messages,
                fmt=schema.model_json_schema(),
                options={
                    "temperature": self._config.temperature,
                    "num_predict": self._config.num_predict,
                },
                think=self._config.think,
            )
            prompt_tokens += int(response.get("prompt_eval_count") or 0)
            completion_tokens += int(response.get("eval_count") or 0)
            try:
                parsed = schema.model_validate_json(_message_content(response))
            except ValidationError as exc:
                last_error = exc
                continue
            usage = self._make_usage(agent, policy, prompt_tokens, completion_tokens)
            self._charge(day, agent, prompt_tokens + completion_tokens)
            return parsed, usage

        usage = self._make_usage(agent, policy, prompt_tokens, completion_tokens)
        self._charge(day, agent, prompt_tokens + completion_tokens)
        raise LLMResponseError(
            f"agent {agent!r}: no valid {schema.__name__} after {attempts} attempt(s): "
            f"{_first_error(last_error)}",
            attempts=attempts,
            usage=usage,
            last_error=last_error,
        )

    def used_tokens(self, agent: str, sim_day: int | None = None) -> int:
        day = self._sim_day() if sim_day is None else sim_day
        return self._used.get((day, agent), 0)

    def _charge(self, day: int, agent: str, tokens: int) -> None:
        self._used[(day, agent)] = self._used.get((day, agent), 0) + tokens

    def _make_usage(
        self,
        agent: str,
        policy: BudgetPolicy,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> LLMUsage:
        cost = (
            prompt_tokens / 1000 * policy.prompt_price_per_1k
            + completion_tokens / 1000 * policy.completion_price_per_1k
        )
        return LLMUsage(
            agent=agent,
            model=self._config.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=round(cost, 6),
        )


def _message_content(response: dict[str, Any]) -> str:
    message = response.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise LLMTransportError(f"ollama response missing message.content: {response!r}"[:300])
    return content


def _first_error(exc: Exception | None) -> str:
    if exc is None:
        return "no response"
    text = str(exc)
    return text.splitlines()[0] if text else exc.__class__.__name__
