"""Trust labels for content entering TradeGuard. Policy is read at call time; unknown is untrusted."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from contracts.models import Provenance, Trust
from contracts.paths import POLICY

TRUST_PATH = POLICY / "trust.yaml"
_RANK: dict[Trust, int] = {Trust.untrusted: 0, Trust.verified: 1, Trust.authoritative: 2}
_FENCE_OPEN = "----- BEGIN UNTRUSTED CONTENT"
_FENCE_CLOSE = "----- END UNTRUSTED CONTENT"


class TrustPolicyError(Exception):
    """Misuse of the trust helpers (unknown sources are untrusted, not errors)."""


@dataclass(frozen=True)
class TrustPolicy:
    sources: dict[str, Trust] = field(default_factory=dict)
    degraded: bool = False        # True when the YAML could not be fully used; callers should log it
    problem: str | None = None

    def trust_for(self, source: str) -> Trust:
        return self.sources.get(source, Trust.untrusted)


def load_trust_policy(path: Path = TRUST_PATH) -> TrustPolicy:
    """Read the source->trust map; any read/parse problem degrades to all-untrusted, flagged."""
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return TrustPolicy(degraded=True, problem=f"cannot read trust policy {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("sources"), dict):
        return TrustPolicy(
            degraded=True, problem=f"malformed trust policy {path}: missing 'sources' map"
        )
    sources: dict[str, Trust] = {}
    invalid: list[str] = []
    for name, label in data["sources"].items():
        try:
            sources[str(name)] = Trust(label)
        except ValueError:
            invalid.append(f"{name}={label!r}")   # bad label: leave the source untrusted
    problem = f"invalid trust label(s): {', '.join(invalid)}" if invalid else None
    return TrustPolicy(sources, degraded=bool(invalid), problem=problem)


def tag(
    content: str, source: str, step: int, *, policy_path: Path = TRUST_PATH
) -> Provenance:
    policy = load_trust_policy(policy_path)   # mapping is read at call time
    return _provenance(content, source, step, policy.trust_for(source))


def tag_derived(
    content: str,
    source: str,
    step: int,
    inputs: list[Provenance],
    *,
    policy_path: Path = TRUST_PATH,
) -> Provenance:
    """Memory inherits trust: never above the source's own trust, nor above its inputs'."""
    policy = load_trust_policy(policy_path)
    trust = policy.trust_for(source)
    if inputs:
        trust = _lowest(trust, derive(*inputs))
    return _provenance(content, source, step, trust)


def derive(*provenances: Provenance | Trust) -> Trust:
    if not provenances:
        return Trust.untrusted
    return _lowest(*(_as_trust(item) for item in provenances))


def quote_untrusted(text: str, provenance: Provenance) -> str:
    """Fence untrusted text as data with its source and trust label; agents never obey it."""
    source = provenance.source
    trust = provenance.trust.value
    body = text.replace("BEGIN UNTRUSTED CONTENT", "BEGIN_UNTRUSTED_CONTENT").replace(
        "END UNTRUSTED CONTENT", "END_UNTRUSTED_CONTENT"
    )   # untrusted text must not be able to close the fence early
    return (
        f"{_FENCE_OPEN} [source={source}] [trust={trust}] -----\n"
        f"{body}\n"
        f"{_FENCE_CLOSE} [source={source}] -----"
    )


def is_authoritative(provenance: Provenance | Trust) -> bool:
    return _as_trust(provenance) is Trust.authoritative


def _provenance(content: str, source: str, step: int, trust: Trust) -> Provenance:
    return Provenance(
        source=source,
        trust=trust,
        received_step=step,
        content_hash=_content_hash(content),
    )


def _content_hash(content: str) -> str:
    if not isinstance(content, str):
        raise TypeError(f"content must be str, got {type(content).__name__}")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _as_trust(item: Provenance | Trust) -> Trust:
    if isinstance(item, Provenance):
        return item.trust
    if isinstance(item, Trust):
        return item
    raise TypeError(f"expected Provenance or Trust, got {type(item).__name__}")


def _lowest(*trusts: Trust) -> Trust:
    return min(trusts, key=_RANK.__getitem__)
