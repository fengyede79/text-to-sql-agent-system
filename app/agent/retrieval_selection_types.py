from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


CandidateType = Literal["metric", "column", "value", "table"]


@dataclass
class RetrievalCandidate:
    candidate_type: CandidateType
    source_node: str
    entity_id: str | None
    entity_name: str
    table_name: str | None
    raw_score: float | None
    normalized_score: float | None = None
    selection_score: float | None = None
    match_signals: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    sql_hints: dict[str, Any] = field(default_factory=dict)
    bound_column_name: str | None = None
    bound_metric_name: str | None = None
    dropped_reason: str | None = None


@dataclass
class RetrievalSelectionPolicy:
    type_weights: dict[CandidateType, float] = field(
        default_factory=lambda: {
            "metric": 1.0,
            "column": 0.85,
            "value": 0.75,
            "table": 0.60,
        }
    )
    match_count_bonus: float = 0.08
    bound_value_bonus: float = 0.12
    unbound_value_penalty: float = 0.25
    metric_support_bonus: float = 0.10
    metadata_missing_penalty: float = 0.10
    max_metrics: int = 5
    max_dimensions: int = 8
    max_filters: int = 8
    max_tables: int = 5


@dataclass
class RetrievalSelectionResult:
    selected_metrics: list[RetrievalCandidate]
    selected_dimensions: list[RetrievalCandidate]
    selected_filters: list[RetrievalCandidate]
    selected_tables: list[RetrievalCandidate]
    dropped_candidates: list[RetrievalCandidate]
    selection_summary: dict[str, Any]
    prompt_context: str
