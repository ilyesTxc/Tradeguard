"""DEV STAND-IN for T1's llm/client.py: implements contracts.interfaces.LLM against local Ollama.
Swap for T1's client at integration. Model from env TRADEGUARD_MODEL (default qwen3.5:4b, fits an 8 GB GPU)."""
from __future__ import annotations

import os

import ollama
from pydantic import BaseModel, ValidationError

from contracts.models import LLMUsage
from agents import policy

DEFAULT_MODEL = "qwen3.5:4b"


class OllamaDevLLM:
    def __init__(self, model: str | None = None, seed: int = 7, host: str | None = None) -> None:
        self.model = model or os.environ.get("TRADEGUARD_MODEL", DEFAULT_MODEL)
        self.seed = seed
        self.client = ollama.Client(host=host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))

    def complete(self, agent: str, messages: list[dict], schema: type[BaseModel]) -> tuple[BaseModel, LLMUsage]:
        prompt_toks = completion_toks = 0
        last_err: Exception | None = None
        for _ in range(2):  # retry once on invalid JSON
            resp = self.client.chat(model=self.model, messages=messages, format=schema.model_json_schema(),
                                    think=False, options={"temperature": 0, "seed": self.seed, "num_ctx": 8192})
            prompt_toks += resp.get("prompt_eval_count") or 0
            completion_toks += resp.get("eval_count") or 0
            try:
                return schema.model_validate_json(resp["message"]["content"]), self._usage(agent, prompt_toks, completion_toks)
            except ValidationError as exc:
                last_err = exc
        raise ValueError(f"model returned invalid JSON twice: {last_err}")

    def _usage(self, agent: str, p: int, c: int) -> LLMUsage:
        price = policy.budgets().get("llm", {})
        cost = p / 1000 * float(price.get("price_per_1k_prompt_tokens", 0)) + \
            c / 1000 * float(price.get("price_per_1k_completion_tokens", 0))
        return LLMUsage(agent=agent, model=self.model, prompt_tokens=p, completion_tokens=c, cost_usd=round(cost, 6))
