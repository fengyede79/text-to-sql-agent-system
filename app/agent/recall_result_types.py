from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


@dataclass
class RecallHit:
    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]
    matched_keywords: list[str] = field(default_factory=list)
    match_count: int = 0
    score_history: list[float] = field(default_factory=list)


@dataclass
class MetricRecallHit(RecallHit):
    pass


@dataclass
class ColumnRecallHit(RecallHit):
    pass


@dataclass
class ValueRecallHit(RecallHit):
    pass


def merge_recall_hit(current: RecallHit, incoming: RecallHit) -> RecallHit:
    best = incoming if incoming.score > current.score else current
    keywords = list(dict.fromkeys(current.matched_keywords + incoming.matched_keywords))
    scores = current.score_history + incoming.score_history
    return replace(
        best,
        matched_keywords=keywords,
        match_count=len(keywords),
        score_history=scores,
    )
