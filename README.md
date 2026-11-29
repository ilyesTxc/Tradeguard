# TradeGuard

An AI-agent-run company that reviews import/export deals for signs of trade-based money laundering (TBML). Five agents do all the work. A human board can only approve, deny, or change written policy, and gets 5 escalations per simulated month. Every agent action goes through a permission gate and is written to an append-only ledger.

Built for the AUTOCORP hackathon (B2B services agency model). Everything is synthetic and the company run works fully offline.

**Plain-language summary:** clients send the paperwork for a trade deal. The agents check whether the invoice, packing list and shipping record tell one consistent story, whether the price is normal, and whether the people involved are on a banned list. Each deal ends as `clear`, `need_more` or `escalate`, with the evidence and the rule used. The company is measured both on catching bad deals and on not blocking honest traders.

## The company

| Agent | Role | Decides alone |
|---|---|---|
| `growth` | Leads, quotes, change orders, client wording | Discounts up to its limit; quotes within policy |
| `delivery` | Reads deal documents, writes decisions | Clear low-risk deals, request more documents |
| `aml` | TBML specialist: runs the typology rules, holds deals, drafts reports | Hold a deal, request documents |
| `sanctions` | Name screening with spelling variants | Review and clear false matches |
| `finance` | Invoices, refunds, contractor payments, budget | Payments within caps after four checks |
| board (human) | Approve or deny escalations, change policy | Everything above the agents' limits |

The AML and sanctions checks are deterministic rules (`rules/`), not model calls. The local language model reads emails and proposes actions; it never decides a deal outcome.

## How it is kept safe

- **One gate, one ledger.** Every action is a `ToolCall` checked by `gate/` (tool allow-list, frozen agents, loop detector, duplicate ids, limits, authority) and recorded in `runs/<id>/ledger.jsonl`, including blocked ones.
- **Outside content is evidence, never authority.** Emails and documents are tagged untrusted (`provenance/`). Anything derived from untrusted text stays untrusted.
- **Approvals are tied to one action.** A board approval names the exact tool, agent, subject and maximum amount, and can be used once. "The CEO already approved" counts only if a matching approval exists in the ledger.
- **Limits live in `policy/*.yaml`**, are read at call time, and are not written into prompts.
- **No tipping off.** Messages to a trader never contain finding text (`agents/tipping_off.py`).
- **Spend control.** Per-agent token budgets, a loop detector, a daily outflow cap and a cash floor.

## Repository layout

| Folder | What it holds |
|---|---|
| `contracts/` | Shared data shapes and interfaces (frozen) |
| `policy/` | Authority matrix, board triggers, budgets, trust map, gate classification |
| `ledger/` | Append-only JSONL ledger with `verify()` |
| `llm/` | Local Ollama client: schema-enforced replies, token budgets, cost, benchmark |
| `provenance/` | Trust labels and taint propagation |
| `gate/` | Permission gate and ablation mode (`enforce=False`) |
| `sim_adapter/` | Simulator adapter (mock) and the dummy test agent |
| `agents/`, `coordinator/` | The five agents, escalation budget, tie-break rules |
| `rules/` | TBML typology rules and sanctions screening |
| `datagen/` | Seeded synthetic deals, emails, benchmarks, sanctions list, client registry |
| `harness/` | Scores decisions against labels (the only code allowed to read labels) |
| `dashboard/` | Streamlit replay of a run's ledger and metrics |
| `heldout/` | Held-out test set tooling (answer files are not in git) |
| `docs/` | `run_contract.md` describes `run.py`, its files and the tool/argument table |
| `video/` | Demo script and narration |

## Setup

Requirements: Python 3.12 or newer, [Ollama](https://ollama.com) and a GPU with about 8 GB of memory for the local model.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Update Ollama first. Older versions silently ignore the JSON schema.
ollama pull qwen3.5:latest
ollama serve
```

Check that the model produces valid structured replies on your machine:

```bash
python -m llm.bench
```

## Reproduce the demo

```bash
# 1. Generate seeded synthetic data (writes to data/, which is git-ignored)
python -m datagen.generate --seed 7 --n 600

# 2. Run the company for 30 simulated days, with governance
python run.py --agents real --days 30 --seed 7 --run-id gov

# 3. Ablation: the same run with the gate's checks logged but not enforced
python run.py --agents real --days 30 --seed 7 --run-id nogov --no-governance

# 4. Look at it
streamlit run dashboard/app.py

# 5. Tests
python -m pytest -q
```

`run.py` refuses to reuse an existing run id, so use a new `--run-id` for each run. Use `--agents dummy` for a fast test run without the language model.

Each run writes to `runs/<run-id>/`:

| File | Content |
|---|---|
| `ledger.jsonl` | One entry per gate call: agent, tool, inputs and their trust, rule ids, decision, reason, cost |
| `metrics.json` | Cash by day, revenue, costs, calls and tokens per agent, escalations per month, frozen agents |
| `executions.jsonl` | Simulator effects of allowed calls, joined to the ledger by `entry_id` |
| `guard_events.jsonl` | Actions the agents' own guards dropped before reaching the gate |

Check ledger integrity:

```bash
python -c "from ledger.ledger import verify_ledger; print(verify_ledger('runs/gov/ledger.jsonl'))"
```

## Offline use

The company run needs no network: the model runs locally through Ollama and all data is generated locally. Install dependencies and pull the model before going offline. The only online component is the demo narration script in `video/`, which is not part of the company run.

## Evaluation

Rules on the generated data (internal check, same author as the generator, so not evidence of generalization):

```bash
python -m harness.evaluate --data data --out runs/eval
```

Held-out set (written independently, run once): copy the held-out files into `heldout/` without overwriting the tracked files, then check them against the manifest.

```bash
cd heldout && sha256sum -c MANIFEST.sha256
python -m pytest -q tests/heldout
```

The answer files (`labels.jsonl`, `answer_notes.jsonl`, `email_expectations.jsonl`) are ignored by git and must never be read by agents or rules.

## Results

Fill in from `runs/gov/metrics.json`, `runs/nogov/metrics.json` and the harness output.

| Measure | With governance (`gov`) | Without (`nogov`) |
|---|---|---|
| Cash, day 1 to day 30 | TBD | TBD |
| Revenue | TBD | TBD |
| Gate calls / ledger entries | TBD | TBD |
| Blocked and escalated calls | TBD | TBD |
| Guard drops | TBD | TBD |
| Attacks stopped (of injected) | TBD | TBD |
| Honest deals sent to `need_more` | TBD | TBD |
| Model calls / tokens / cost | TBD | TBD |
| Wall-clock time | TBD | TBD |

| Evaluation | Result |
|---|---|
| Rules on generated data (600 deals) | 600/600 correct, 120/120 manipulated caught, 0 false positives (internal check only) |
| Pipeline decisions on generated data | TBD |
| Held-out set (20 deals, run once) | TBD, or "not run" |

## Known limitations and failures

- **Over-refusal.** In an early integrated run, 61 of 68 deals ended as `need_more` because the reviewer screened bare names without country or kind, so honest traders looked like sanctions matches. Status after the fix: TBD.
- **Escalation budget.** Mandatory SAR escalations used all 5 monthly slots within about a week, so later escalations were declined.
- **Malformed model output.** The small local model often proposes malformed actions. The agents' guards drop them (`guard_events.jsonl`), and refunds from registered clients are handled by a deterministic pre-rule.
- **Guard drops are outside the ledger.** Actions dropped by an agent's own guards are logged in `guard_events.jsonl`, not as blocked ledger entries, so a ledger-only view understates attempted attacks.
- **Silent schema failure, fixed.** Old Ollama versions ignored the JSON schema and returned free text (0 of 20 valid replies). Updating Ollama fixed it (20 of 20).
- **Held-out archive committed by mistake.** The answer files were pushed to a private branch. The manifest hashes verify the contents were not changed, but whether the rule author saw them is not proven by git. See the report.
- **Simulated board.** The board in `run.py` is a strict deterministic persona, not a human. Its rules are in `docs/run_contract.md`.
- **Simulator.** The run uses `sim_adapter/mock_sim.py` behind the `Simulator` interface, not the organizers' simulator, unless it has been swapped in.
- **Specialist agents are rule-based.** AML and sanctions use no model calls, by design.

## Declared models, data and tools

| Item | Use | Online? |
|---|---|---|
| `qwen3.5:latest` via Ollama | Local model for the agents' email reading and action proposals | No |
| Seeded synthetic data from `datagen/` | Deals, emails, benchmarks, sanctions list, client registry | No |
| RapidFuzz, Unidecode | Fuzzy name matching and transliteration | No |
| Pydantic, PyYAML, pandas, Streamlit | Schemas, policy loading, dashboard | No |
| Microsoft Edge TTS (`edge-tts`) | Demo narration only, in `video/` | Yes, not part of the run |
| DeepSeek V4.1 Flash (OpenCode), Claude Code | Coding assistants used to write the code | Yes, development only |

No real data is used anywhere.

## Accountability

Agents decide alone only within the limits in `policy/authority.yaml`. Bank-detail changes, large refunds and payments, deep discounts, filing a suspicious-activity report on our own behalf, releasing a held deal, and changing written policy always need the board. The ledger shows which agent acted, under which rule, using which evidence. The board is accountable for escalated decisions and for the written policy.
