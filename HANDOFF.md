# T3 handoff — Data, rules, harness, dashboard

Branch: `NamouchiBranch`. Owner: teammate 3 (EE). Built against the **real**
`contracts/` in this repo — no draft schemas were pushed.

## Commands

```powershell
python -m datagen.generate --seed 7 --n 600
python -m harness.evaluate --data data --out runs/eval
python -m dashboard.fakes --seed 7 --days 30
streamlit run dashboard/app.py
pytest -q
```

Current internal result on 600 seeded deals: **100% agreement, 120/120 catches,
0 false positives, 0 hard-negative false positives**. This is self-generated
data; report held-out results separately.

## What each teammate needs

| Folder | Provides | Contract |
|---|---|---|
| `datagen/` | `generate(seed, n_deals)` | `DataGen` in `contracts/interfaces.py` |
| | Writes `data/{deals,labels,benchmarks,sanctions,emails}.jsonl` | `contracts/paths.py` |
| `rules/` | `check_deal(deal, benchmarks) -> list[Finding]` | `Rules` protocol |
| | `screen(names, sanctions, *, countries, kinds) -> list[SanctionsMatch]` | `Rules` protocol |
| | `decide(deal, benchmarks, sanctions, *, exclude) -> Decision` | extra helper for harness/dashboard |
| `harness/` | `evaluate(data_dir, *, exclude)` → JSON + Markdown | T3 task sheet |
| `dashboard/` | `make_fake_ledger(seed, days) -> Path` | `dashboard/fakes.py` |
| | Streamlit app over `runs/<id>/ledger.jsonl` + `metrics.json` | T3 task sheet |

Rules are pure: no model, no network, no labels, no branching on deal IDs.

## Rule IDs (stable)

`TBML-PRICE-01`, `TBML-DUP-01`, `TBML-CONSIST-01`, `TBML-SHIP-01`,
`TBML-LINK-01`, `TBML-STRUCT-01`, `TBML-REFUND-01`, `TBML-THIRDPARTY-01`,
`TBML-SANCTION-01`.

Sanctions threshold is read from `policy/authority.yaml` at call time.
`screen()` keeps honest lookalikes clear by requiring matching country/kind in
addition to a high fuzzy score.

## Board budget

`policy/board_triggers.yaml` caps the human board at **5 escalations/month**
(2 reserved for mandatory categories). Our rules only *recommend* escalation;
T2's coordinator must select the cases actually sent to the board and record
them in the ledger.

## Integration notes

- `contracts/`, `AGENTS.md`, `policy/` were **not edited**.
- Tests live in `tests/<folder>/` as required by `AGENTS.md`.
- `video/` contains a draft demo storyboard/voiceover from the local prototype;
  refresh its numbers after integration before recording.
- Generated `data/*.jsonl` and `runs/*` are git-ignored; regenerate with the
  commands above.
