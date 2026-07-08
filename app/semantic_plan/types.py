from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


SemanticPlanAction = Literal["run_query", "ask_clarification", "direct_message"]
SemanticPlanIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "unsupported",
    "chitchat",
    "security_risk",
]
ComparisonType = Literal["none", "ranking", "trend", "wow", "mom", "yoy", "difference"]
SortDirection = Literal["asc", "desc"]
TimeGrain = Literal["day", "week", "month", "quarter", "year"]
FilterOperator = Literal["=", "!=", ">", ">=", "<", "<=", "contains", "in"]
FilterSemanticType = Literal[
    "region",
    "store",
    "product",
    "customer",
    "channel",
    "membership",
    "date",
    "unknown",
]

_REASON_MAX_LENGTH = 500


def _normalize_text_items(value):
    if value is None:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


class PlanTimeRange(BaseModel):
    text: str
    normalized: str | None = None
    grain: TimeGrain | None = None


class PlanComparison(BaseModel):
    type: ComparisonType = "none"
    direction: SortDirection | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    text: str | None = None


class PlanFilter(BaseModel):
    text: str
    operator: FilterOperator = "="
    semantic_type: FilterSemanticType = "unknown"


class SemanticPlan(BaseModel):
    action: SemanticPlanAction
    intent: SemanticPlanIntent
    normalized_query: str
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[PlanFilter] = Field(default_factory=list)
    time_range: PlanTimeRange | None = None
    comparison: PlanComparison | None = None
    missing_slots: list[str] = Field(default_factory=list)
    retrieval_queries: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(max_length=_REASON_MAX_LENGTH)

    @field_validator("confidence")
    @classmethod
    def _reject_non_finite_confidence(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("confidence must be a finite number between 0 and 1")
        return value

    @field_validator("metrics", "dimensions", "missing_slots", "retrieval_queries", "risk_flags", mode="before")
    @classmethod
    def _coerce_text_lists(cls, value):
        return _normalize_text_items(value)

    @field_validator("filters", mode="before")
    @classmethod
    def _coerce_filters(cls, value):
        if value is None:
            return []
        return value

    @model_validator(mode="after")
    def _validate_semantic_contract(self):
        allowed = {
            "run_query": {"data_query"},
            "ask_clarification": {"data_query", "ambiguous_data_query"},
            "direct_message": {"unsupported", "chitchat", "security_risk"},
        }
        if self.intent not in allowed[self.action]:
            raise ValueError("action and intent are inconsistent")
        if self.action == "ask_clarification" and not self.missing_slots:
            raise ValueError("clarification plan has no missing slots")
        if self.intent == "security_risk" and not self.risk_flags:
            raise ValueError("security risk plan has no risk flags")
        if self.action == "run_query" and not self.has_retrieval_signal():
            raise ValueError("run query plan has no retrieval signal")
        return self

    def has_retrieval_signal(self) -> bool:
        return bool(
            self.retrieval_queries
            or self.metrics
            or self.dimensions
            or self.filters
            or self.time_range is not None
        )


class SemanticKeywordBuildResult(BaseModel):
    status: Literal["used", "skipped", "low_confidence", "invalid_action", "empty"]
    semantic_keywords_used: bool
    semantic_keywords: list[str] = Field(default_factory=list)
    reason: str
