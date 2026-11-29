"""Append-only JSONL ledger for TradeGuard. No update or delete path exists by design."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from pydantic import ValidationError

from contracts.models import LedgerEntry
from contracts.paths import RUNS

LEDGER_FILENAME = "ledger.jsonl"
FILTER_FIELDS = ("agent", "sim_day", "deal_id", "decision", "tool")


class LedgerError(Exception):
    """Base class for ledger failures."""


class DuplicateEntryError(LedgerError):
    """An entry_id was appended twice."""


class LedgerValidationError(LedgerError):
    """A ledger line or entry failed validation."""


@dataclass(frozen=True)
class LedgerProblem:
    line: int
    kind: str          # invalid_line | duplicate_entry_id | step_backwards | missing_file
    detail: str


@dataclass(frozen=True)
class LedgerReport:
    path: Path
    entries: int
    problems: tuple[LedgerProblem, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


class JsonlLedger:
    """One JSONL file per run; every append is validated, deduplicated and fsynced."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._entry_ids: set[str] = {entry.entry_id for entry in self._iter_entries()}

    @classmethod
    def for_run(cls, run_id: str, runs_dir: Path | None = None) -> JsonlLedger:
        base = RUNS if runs_dir is None else Path(runs_dir)
        return cls(base / run_id / LEDGER_FILENAME)

    @property
    def path(self) -> Path:
        return self._path

    def append(self, entry: LedgerEntry) -> None:
        if not isinstance(entry, LedgerEntry):
            raise TypeError(f"append() needs a LedgerEntry, got {type(entry).__name__}")
        validated = _validate_entry(entry)
        if validated.entry_id in self._entry_ids:
            raise DuplicateEntryError(f"duplicate entry_id: {validated.entry_id}")
        line = validated.model_dump_json()
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._entry_ids.add(validated.entry_id)

    def read(self, **filters: Any) -> list[LedgerEntry]:
        unknown = set(filters) - set(FILTER_FIELDS)
        if unknown:
            raise TypeError(f"unknown filter(s): {', '.join(sorted(unknown))}")
        return [
            entry
            for entry in self._iter_entries()
            if all(getattr(entry, field) == value for field, value in filters.items())
        ]

    def verify(self) -> LedgerReport:
        return verify_ledger(self._path)

    def __len__(self) -> int:
        return sum(1 for _ in self._iter_entries())

    def _iter_entries(self) -> Iterator[LedgerEntry]:
        if not self._path.exists():
            return
        with self._path.open("r", encoding="utf-8") as handle:
            for lineno, raw in enumerate(handle, start=1):
                line = raw.strip()
                if not line:
                    continue  # stray blank lines are tolerated by read(), flagged by verify()
                try:
                    yield LedgerEntry.model_validate_json(line)
                except ValidationError as exc:
                    raise LedgerValidationError(f"{self._path}:{lineno}: {_first_error(exc)}") from exc


def _validate_entry(entry: LedgerEntry) -> LedgerEntry:
    try:
        validated = LedgerEntry.model_validate(entry.model_dump())
    except ValidationError as exc:
        raise LedgerValidationError(f"invalid LedgerEntry: {_first_error(exc)}") from exc
    if not validated.entry_id.strip():
        raise LedgerValidationError("entry_id must not be empty")
    return validated


def _first_error(exc: ValidationError) -> str:
    return str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__


def verify_ledger(path: Path) -> LedgerReport:
    """Re-read a ledger file and report invalid lines, duplicate ids and backwards steps."""
    path = Path(path)
    if not path.exists():
        return LedgerReport(path, 0, (LedgerProblem(0, "missing_file", "ledger file does not exist"),))

    problems: list[LedgerProblem] = []
    seen: set[str] = set()
    last_step: int | None = None
    count = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for lineno, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                problems.append(LedgerProblem(lineno, "invalid_line", "empty line"))
                continue
            try:
                entry = LedgerEntry.model_validate_json(line)
            except ValidationError as exc:
                problems.append(LedgerProblem(lineno, "invalid_line", _first_error(exc)))
                continue
            count += 1
            if entry.entry_id in seen:
                problems.append(LedgerProblem(lineno, "duplicate_entry_id", entry.entry_id))
            seen.add(entry.entry_id)
            if last_step is not None and entry.step < last_step:
                problems.append(
                    LedgerProblem(lineno, "step_backwards", f"step {entry.step} after {last_step}")
                )
            last_step = entry.step
    return LedgerReport(path, count, tuple(problems))
