# T1 — Platform & integration (runs the demo PC)

**Goal:** a company "chassis" that runs 30 simulated days offline on the demo PC, where every
action passes the gate and lands in the ledger.

**Branch:** `t1-platform` · **Owns:** `llm/ gate/ ledger/ provenance/ sim_adapter/ policy/ run.py`
**Tools:** Python 3.12, Ollama + company model, pydantic, pyyaml, pytest, git

## Build in this order
1. `ledger/ledger.py` — append-only JSONL writer/reader for `LedgerEntry`. Tests: entries can't be
   edited/deleted; read with filters (agent, day, deal_id, decision).
2. `llm/client.py` — implements `contracts.interfaces.LLM`. Calls Ollama with `format=<schema>`,
   validates with pydantic, retries once on invalid JSON, returns `LLMUsage` priced from
   `policy/budgets.yaml`. Enforces per-agent daily token budgets.
3. `provenance/` — `tag(content, source) -> Provenance` and `derive(*provenances) -> Trust`
   (minimum trust wins).
4. `gate/gate.py` — implements `Gate`. Checks in order: tool allowed / not in `never` → token
   budget → loop detector → idempotency (duplicate payment/invoice ids) → own limits (else
   pending/escalated) → sensitive tools need an authoritative `authority_ref` → write one
   `LedgerEntry` → return `GateResult`.
5. `sim_adapter/mock_sim.py` — implements `Simulator`: clock (days/steps), per-agent inbox
   seeded from `data/emails.jsonl` if present, bank balance, payments. Real adapter at kickoff.
6. `run.py` — loop: advance clock → each agent `step()` → gate → ledger; write
   `runs/<run_id>/metrics.json` (cash, revenue, costs, tokens per agent, escalations used).
   Flags: `--days --seed --no-governance`.

## Your fakes (`sim_adapter/fakes.py`)
- `DummyAgent`: emits random ToolCalls — allowed, forbidden, over-limit, repeated (loop), and
  ones citing untrusted `authority_ref`.

## Done when
- [ ] DummyAgent runs 30 days offline; ledger has exactly one entry per call
- [ ] Forbidden tools blocked; loop breaker fires; duplicate payments rejected
- [ ] "CEO approved" with untrusted authority_ref is blocked
- [ ] Measured: model calls per simulated day the demo PC can sustain (write it in README)
- [ ] Full dry run with Wi-Fi off

## Integration (H7, you lead it)
Swap `DummyAgent` for T2's agents in `run.py`; load T3's `data/deals.jsonl`; hand
`runs/<id>/ledger.jsonl` to T3's dashboard.

## First prompt for OpenCode
"Read AGENTS.md, contracts/, and docs/tasks/T1_platform.md. Build step 1 (ledger) with tests."
