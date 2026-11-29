"""Fuzzy sanctions screening with policy-driven threshold and secondary checks."""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler
from unidecode import unidecode

from contracts.models import SanctionsEntry, SanctionsMatch

_PUNCT = re.compile(r"[^a-z0-9 ]+")
_SUFFIXES = {"company": "co", "corporation": "corp", "incorporated": "inc", "limited": "ltd"}
_ROLE_KIND = {"vessel_owner": "vessel", "importer": "company", "exporter": "company"}


def _threshold() -> float:
    """Read the policy at call time; no numbers baked into prompts or rules."""
    path = Path(__file__).resolve().parents[1] / "policy" / "authority.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return float(data.get("sanctions", {}).get("limits", {}).get("probable_match_score", 90))


def normalize(name: str) -> str:
    tokens = _PUNCT.sub(" ", unidecode(name).lower()).split()
    return " ".join(_SUFFIXES.get(token, token) for token in tokens)


def _score(a: str, b: str) -> float:
    return 0.6 * fuzz.token_set_ratio(a, b) + 0.4 * JaroWinkler.similarity(a, b) * 100


def screen(
    names: list[str],
    sanctions: list[SanctionsEntry],
    *,
    countries: list[str | None] | None = None,
    kinds: list[str | None] | None = None,
    threshold: float | None = None,
) -> list[SanctionsMatch]:
    """Screen names and aliases. is_probable requires score + country/kind checks."""
    cutoff = _threshold() if threshold is None else threshold
    matches: list[SanctionsMatch] = []
    for i, name in enumerate(names):
        target = normalize(name)
        best: SanctionsMatch | None = None
        for entry in sanctions:
            for listed, matched_on in [(entry.name, "name"), *[(a, "alias") for a in entry.aliases]]:
                score = _score(target, normalize(listed))
                is_probable = score >= cutoff
                if is_probable and countries and i < len(countries) and entry.country:
                    is_probable = countries[i] == entry.country
                if is_probable and kinds and i < len(kinds) and entry.kind:
                    expected = _ROLE_KIND.get(kinds[i] or "", kinds[i])
                    is_probable = expected == entry.kind
                if best is None or score > best.score:
                    best = SanctionsMatch(
                        query_name=name, entry_id=entry.entry_id, listed_name=listed,
                        score=round(score, 1), matched_on=matched_on, is_probable=is_probable,
                    )
        if best is not None:
            matches.append(best)
    return matches
