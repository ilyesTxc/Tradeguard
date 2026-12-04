# run.py contract (T1)

For T2 (agents) and T3 (harness/dashboard). The shapes come from `contracts/`. This file only
describes how `run.py` wires them together and what it writes.

## CLI

```
python run.py [--days 30] [--seed 0] [--no-governance] [--agents dummy|real] [--run-id ID]
              [--runs-dir runs] [--steps-per-day 8] [--starting-balance 10000] [--no-auto-unfreeze]
```

- The default `--run-id` is `s<seed>-<UTC timestamp>`. Pass `--run-id` to get reproducible paths.
  An existing, non-empty run dir is refused, because the ledger is append-only.
- `--no-governance` is the ablation. The gate runs with `enforce=False`, so every check is logged as
  `would_block` and the call is allowed. Allowed calls **are** applied to the simulator.
- Exit code 0 means success. Exit code 2 means a setup error (for example `--agents real` without
  `agents/`), printed as `error: ...` with no traceback.

## Hook for `--agents real` (T2)

```python
# agents/__init__.py
def build_agents(llm: contracts.interfaces.LLM, seed: int) -> dict[str, contracts.interfaces.Agent]: ...
```

- **Keys:** keys are agent names (`growth`, `delivery`, `finance`, `aml`, `sanctions`). They run in
  that order on every step.
- **LLM client:** `llm` is T1's Ollama client wrapped in a usage recorder. Call
  `llm.complete(agent, messages, schema)`. Every `LLMUsage` it returns, including failed
  attempts, is counted in the metrics.
- **Step inputs:** each step, `agent.step(inbox, messages)` gets `sim.inbox(name)`, where each email
  is returned once and is untrusted. `messages` is `[]` until the coordinator exists.
- **Tool calls:** every returned `ToolCall` goes through `gate.check()`, one at a time.
- **Errors:** an exception from `step()` is logged and counted in `agent_errors`. The run continues.
- **Budget:** `run.py` never enforces the 5-escalations-per-month budget. That belongs to the
  coordinator. `run.py` only counts escalations.

## Simulator effects of allowed calls

| tool | effect | args used |
|---|---|---|
| `pay_contractor` | `sim.pay("cash", contractor_id, amount)` | `contractor_id`, `amount` |
| `issue_refund` | `sim.pay("cash", client_id, amount)` | `client_id`, `amount` |
| `send_email` | `sim.send_email(to_addr, subject, body)` | `to_addr` (or `to`), `subject`, `body` |
| anything else | none (recorded only) | |

- **Errors:** simulator errors, such as an overdraft, an unknown account or a missing arg, are
  recorded and never raised.
- **Known accounts:** `cash` plus counterparties. In dummy mode these are `c1` and `cl1`. In real
  mode they are the party ids, client ids and bank accounts from `data/deals.jsonl`.
- **Board unfreeze:** in dummy mode with governance on, a seeded `board_unfreeze` (also gated and
  ledgered) recovers frozen agents. It is disabled with `--no-auto-unfreeze` and never used in real
  mode.

## Files in `runs/<run_id>/`

### `ledger.jsonl` (single source of truth)
- **Format:** one `LedgerEntry` per gate call, written by the gate, including blocked calls and
  board calls.
- **Ablation:** in ablation mode, entries have `decision="allowed"` and `checks["would_block"]`
  names the check that would have stopped them.

### `executions.jsonl`
One row per **allowed** call, in order, joined to the ledger by `entry_id`:

| field | meaning |
|---|---|
| `entry_id` | ledger entry of the call |
| `call_id`, `agent`, `tool`, `sim_day`, `step` | copied from the call and clock |
| `would_block` | true if the gate would have stopped it (ablation) |
| `effect` | `payment`, `email` or `none` |
| `ok` | simulator accepted it |
| `result_id` | payment id or mail id (when ok) |
| `amount`, `to_account` / `to_addr` | for payments / emails (when ok) |
| `error` | reason (when not ok) |

### `metrics.json`

| field | meaning |
|---|---|
| `run_id`, `seed`, `days`, `steps_per_day`, `governance`, `agents` | run settings |
| `trust_degraded`, `trust_problem` | `policy/trust.yaml` unusable, so everything is untrusted (also logged) |
| `starting_balance`, `final_cash` | cash at start and end |
| `cash_by_day` | `{"1": balance at end of day 1, ...}` |
| `revenue` | sum of allowed `issue_invoice` totals |
| `costs` | `contractor_payouts`, `refunds` (successful payments), `llm`, `total` |
| `calls_by_agent` | `{agent: {allowed, blocked, escalated, pending, would_block}}` |
| `tokens_by_agent`, `cost_by_agent` | from recorded `LLMUsage` (0 in dummy mode) |
| `escalations_by_month`, `escalations_total` | gate escalations per 30-day month (counted, not capped) |
| `frozen_agents` | agents frozen at the end |
| `gate_calls`, `ledger_entries` | always equal (one entry per call) |
| `executions`, `sim_errors`, `sim_errors_by_tool` | simulator outcomes |
| `agent_errors` | `step()` exceptions per agent |
| `wall_clock_s` | elapsed seconds (the only non-deterministic field) |

**Determinism:** the same seed and run id give identical `ledger.jsonl` and `executions.jsonl`,
and identical `metrics.json` apart from `wall_clock_s`.
