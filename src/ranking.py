"""Versioned, deterministic ranking; scores are heuristic, not probabilities."""
from collections import defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from typing import Iterable

from rapidfuzz import fuzz
from src.matching import (
    CandidateIndex, Record, address_key, name_key, postcode_key, STOP_WORDS,
)

ALGORITHM = 'ranked-v1'


@dataclass(frozen=True)
class Policy:
    auto: int = 90
    review: int = 65
    margin: int = 5
    min_name: int = 85

    def __post_init__(self) -> None:
        if any(type(value) is not int for value in (self.auto, self.review, self.margin, self.min_name)):
            raise ValueError('Policy thresholds must be integers')
        if not 0 <= self.review <= self.auto <= 100 or not 0 <= self.margin <= 100 or not 0 <= self.min_name <= 100:
            raise ValueError('Invalid matching policy')

    def fingerprint(self) -> str:
        return sha256(json.dumps({'algorithm': ALGORITHM, **asdict(self)}, sort_keys=True).encode()).hexdigest()


def tokens(record: Record) -> set[str]:
    return {t for t in name_key(record.name).split() if len(t) >= 4 and t not in STOP_WORDS}


class RankedIndex:
    """Bounded union: legacy candidates plus rare complete name-token passes."""
    def __init__(self, records: Iterable[Record], limit: int = 200) -> None:
        if limit < 2:
            raise ValueError('limit must be >= 2')
        ordered = sorted(records, key=lambda r: r.id)
        self.legacy = CandidateIndex(ordered, limit=limit)
        self.buckets: dict[str, list[Record]] = defaultdict(list)
        self.limit = limit
        for record in ordered:
            for token in tokens(record):
                self.buckets[token].append(record)

    def candidates(self, record: Record) -> list[Record]:
        old = self.legacy.candidates(record)
        # Reserve up to a quarter of the budget for additional rare-token hits.
        result = {c.id: c for c in old[:self.limit - self.limit // 4]}
        keys = sorted(tokens(record), key=lambda k: (len(self.buckets.get(k, [])), k))
        extra_budget = self.limit // 4
        for key in keys:
            for c in self.buckets.get(key, []):
                if extra_budget and c.id not in result:
                    result[c.id] = c
                    extra_budget -= 1
                if not extra_budget:
                    break
            if not extra_budget:
                break
        for c in old:
            if len(result) >= self.limit:
                break
            result.setdefault(c.id, c)
        return list(result.values())


@dataclass(frozen=True)
class Evidence:
    score: float
    name: float
    corroborated: bool


def evidence(a: Record, b: Record) -> Evidence:
    n1, n2 = name_key(a.name), name_key(b.name)
    a1, a2 = address_key(a.address), address_key(b.address)
    p1, p2 = postcode_key(a.postcode), postcode_key(b.postcode)
    n = fuzz.ratio(n1, n2) if n1 and n2 else 0.0
    ad = fuzz.ratio(a1, a2) if a1 and a2 else None
    pc = float(100 * (p1 == p2)) if p1 and p2 else None
    weight = .55 + (.30 if ad is not None else 0) + (.15 if pc is not None else 0)
    value = (.55*n + .30*(ad or 0) + .15*(pc or 0))/weight
    # Name alone must never qualify as automatic evidence.
    corroborated = bool((ad is not None and ad >= 80) or pc == 100)
    return Evidence(round(value, 2), round(n, 2), corroborated)


@dataclass(frozen=True)
class RankedMatch:
    record: Record
    score: float
    status: str


def rank(query: Record, candidates: Iterable[Record], policy: Policy) -> list[RankedMatch]:
    scored = [(c, evidence(query, c)) for c in candidates]
    scored.sort(key=lambda pair: (-pair[1].score, pair[0].id))
    if not scored:
        return []
    top = scored[0][1]
    gap = top.score - scored[1][1].score if len(scored) > 1 else 100.0
    auto = top.score >= policy.auto and top.name >= policy.min_name and top.corroborated and gap >= policy.margin and gap > 0
    return [RankedMatch(c, e.score, 'auto_match' if i == 0 and auto else 'review')
            for i, (c, e) in enumerate(scored) if e.score >= policy.review]
