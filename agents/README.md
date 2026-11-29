# agents/ + coordinator/ (T2)

## Layout
| File | Role |
|---|---|
| `base.py` | Shared loop: inbox + messages → `pre_rules` (deterministic) → LLM plan → guards → `ToolCall`s |
| `growth.py` `delivery.py` `finance.py` `aml.py` `sanctions.py` | One agent each; role guards in `guard_role` |
| `prompts/*.md` | Role sheets + `_common.md` hard rules. No numbers: limits come from `policy/` |
| `reviewer.py` | `Reviewer.review(deal) -> Decision`, deterministic from findings + sanctions matches |
| `tipping_off.py` | Blocks suspicion language to non-clients; neutral template for document requests to traders |
| `change_orders.py` | Scope-change detection and pricing from `budgets.yaml` |
| `trust.py` | Taint helpers (`min_trust`) + `AuthorityRegistry` (only coordinator/board/policy add records) |
| `tools.py` | T2's proposed arg shapes per tool + required-arg check |
| `team.py` | Runs the five agents in fixed order; every call → coordinator precheck → `gate.check` |
| `dev_llm.py` | DEV ONLY Ollama client (stand-in for T1's `llm/client.py`) |
| `devloop.py` | `python -m agents.devloop --steps 3`: live model + PassGate + fakes |
| `fakes.py` | PassGate, FakeRules, ScriptedLLM, 8 emails, tiny deals |
| `../coordinator/` | `queue.py` messages/deadlines/timeouts, `tiebreak.py`, `escalation.py` (5/month, 2 reserved) |

## Precedence (highest first)
1. Gate (T1) and policy limits
2. Deterministic guards: tool allow-list, required args, authority registry, tipping-off, payment checks, reviewer outcome
3. Tie-break owner: Finance on money, Growth on client wording, AML on holds, Delivery on dates/scope
4. Unresolved → escalate if budget allows, else decline (safe default per request type)

The LLM proposes; it can never change a deal outcome, cite authority from an email, or move money past the checks.

## Integration notes for T1
- Call `Team(llm, rules, ctx).step(gate, inbox_by_agent)` once per sim step.
- Guard drops are not actions, but they are worth a ledger line: `team.guard_events()`.
- `escalate_to_board` is prechecked against the escalation budget before reaching the gate.
- Response tools carry `msg_id` + `decision`: `approve_discount`, `approve_date`, `capacity_check` (answers scope_check).

## Open contract questions (need team agreement)
1. `Rules.screen(names)` gets bare names; secondary checks need country/kind → pass `Party`.
2. No contact field on `Party`: tipping-off relies on a client-address registry (`AgentContext.client_addrs`).
3. `Finding.typology` / `Label.typologies` are free strings → shared enum.
4. Tool arg shapes (`tools.py`) need T1's gate to agree.
5. No `screening_request` message type; using `info` + subject `screening_request`.
