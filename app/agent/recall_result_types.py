from __future__ import annotations

from dataclasses import dataclass, field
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
