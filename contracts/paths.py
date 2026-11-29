"""Where files live. Everything is JSONL: one pydantic model per line (model_dump_json())."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEALS = DATA / "deals.jsonl"              # list[Deal]            written by datagen
LABELS = DATA / "labels.jsonl"            # list[Label]           harness ONLY
BENCHMARKS = DATA / "benchmarks.jsonl"    # list[GoodsBenchmark]
SANCTIONS = DATA / "sanctions.jsonl"      # list[SanctionsEntry]  synthetic only
EMAILS = DATA / "emails.jsonl"            # list[Email]           client/supplier inbox seed
HELDOUT = ROOT / "heldout"                # T2's sealed test set (same formats as data/)
RUNS = ROOT / "runs"                      # runs/<run_id>/ledger.jsonl + metrics.json
POLICY = ROOT / "policy"
