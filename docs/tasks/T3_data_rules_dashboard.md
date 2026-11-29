# T3 — Data, rules, harness & dashboard

**Goal:** realistic fake trade data, accurate detection rules that don't block honest traders,
and a dashboard that explains any run. No language model needed for any of this.

**Branch:** `t3-data` · **Owns:** `datagen/ rules/ harness/ dashboard/`
**Tools:** Python 3.12, Faker, RapidFuzz, unidecode, pandas, Streamlit, pytest, git

## Build in this order
1. `datagen/generate.py` — implements `DataGen`. Seeded. Writes `data/deals.jsonl`,
   `data/labels.jsonl` (truth, harness only), `data/benchmarks.jsonl`, `data/sanctions.jsonl`,
   `data/emails.jsonl`. Mix: ~70% clean, ~20% manipulated, ~10% hard negatives.
   - Goods: 5–8 categories with benchmark price + tolerance band.
   - Parties: importers, exporters, banks, vessel owners; some secretly linked (shared owner/address).
   - Manipulations: over/under-invoicing, reused invoice, missing/inconsistent bill of lading,
     quantity mismatch, vague goods, linked parties, payments just under a threshold,
     refund loop, third-party payer, payout account change.
   - Hard negatives: real price swing (with a note), credit note + reissued invoice, delay
     amendments, small new firm with large genuine order, common name resembling a listed one.
2. `rules/tbml.py` — pure functions, each returns `list[Finding]` with a stable `rule_id`:
   price vs benchmark (tolerance band), duplicate/near-duplicate invoices, cross-document
   consistency (goods, qty, value, parties), shipping evidence present, turnover vs counterparty
   count, linked entities, structuring, refund-to-different-account, third-party payment.
3. `rules/sanctions.py` — normalize (unidecode, lowercase, strip legal suffixes) → RapidFuzz
   (token_set_ratio + Jaro-Winkler) on names and aliases → secondary checks (country, kind) →
   `SanctionsMatch.is_probable`.
4. `rules/__init__.py` — implements `Rules.check_deal()` and `Rules.screen()`.
5. `harness/evaluate.py` — runs rules (or a finished run's decisions) against labels: catches,
   misses, false positives, hard-negative pass rate, per-typology table. Outputs JSON + Markdown.
6. `dashboard/app.py` — Streamlit, reads `runs/<id>/ledger.jsonl` + `metrics.json`. Pages:
   Company (cash, revenue, margin by day) · Deals (outcomes, catches vs false positives) ·
   Escalations (x/5, triggers fired) · Agents & tokens (calls/tokens/cost per agent, per deal) ·
   Ledger explorer (filter + decision card: action → evidence/trust → rule → result → cost).
   Set `browser.gatherUsageStats = false` in `.streamlit/config.toml` (offline).

## Your fakes (`dashboard/fakes.py`)
- `make_fake_ledger(seed, days=30)`: writes a realistic `runs/fake/ledger.jsonl` +
  `metrics.json` following `LedgerEntry`, including blocks, escalations and token costs.

## Rules for fairness
- Rules read deals, benchmarks and sanctions only. **Never labels, never deal ids as inputs.**
- At integration, report results on T2's sealed held-out set separately from your own data.

## Done when
- [ ] `python -m datagen.generate --seed 7` is reproducible
- [ ] Harness: high catch rate, low false positives, hard negatives pass on your data
- [ ] Dashboard renders the fake ledger fully, offline
- [ ] Every rule has a test with one positive and one hard-negative case

## First prompt for OpenCode
"Read AGENTS.md, contracts/, and docs/tasks/T3_data_rules_dashboard.md. Build datagen/ step 1
with a seed and tests that check the clean/manipulated/hard-negative mix."
