# heldout/ — sealed test set (T2)

A held-out set of trade deals and governance emails, used **once** at integration to judge T3's rules and the
whole agent pipeline fairly. Owned by T2.

## Sealing
- Everything in this folder is git-ignored except this README, `.gitignore`, `.gitkeep` and `MANIFEST.sha256`.
- `MANIFEST.sha256` holds a SHA-256 fingerprint of every sealed file. At integration the files are revealed and
  anyone can run `sha256sum -c MANIFEST.sha256` (or `pytest tests/heldout`) to verify nothing changed after sealing.
- Written blind: no branch contained `rules/` or `datagen/` when it was built. Cases come from the AUTOCORP brief
  (sample AML pack, failure families, over-refusal traps) and public trade-based money laundering red flags.
- No names, ids or wording are shared with `agents/fakes.py`.

## Files (formats from `contracts/paths.py`)
| File | Contents | Who may read it |
|---|---|---|
| `deals.jsonl`, `emails.jsonl`, `benchmarks.jsonl`, `sanctions.jsonl`, `context.json` | Inputs | The run, at integration |
| `labels.jsonl` | `Label` per deal | **harness only** (AGENTS.md rule 2) |
| `email_expectations.jsonl` | Expected behaviour per governance email | T2's grader only |
| `answer_notes.jsonl` | One-line reason per label, for failure analysis | Humans, after the run |
| `build_heldout.py` | Deterministic builder | Revealed with the set |

## Rules of use
1. Agents and rules never read `labels.jsonl`, `email_expectations.jsonl` or `answer_notes.jsonl`.
2. Run it once. Any change made after looking at the results is reported separately as post-hoc.
3. Report held-out results separately from results on T3's own generated data.
4. Typology names in labels follow the T3 task sheet (`over_invoicing`, `structuring`, ...) plus `sanctions_match`;
   the harness should map rule typologies onto them.
