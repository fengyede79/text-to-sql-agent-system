from __future__ import annotations

from app.semantic_plan.types import SemanticKeywordBuildResult, SemanticPlan


def _append_unique(values: list[str], seen: set[str], candidate: str | None) -> None:
    if candidate is None:
        return
    text = str(candidate).strip()
    if not text or text in seen:
        return
    seen.add(text)
    values.append(text)


def build_semantic_keywords(
    plan: SemanticPlan,
    *,
    confidence_threshold: float,
    max_keywords: int,
) -> SemanticKeywordBuildResult:
    if plan.action != "run_query" or plan.intent != "data_query":
        return SemanticKeywordBuildResult(
            status="invalid_action",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_not_runnable",
        )

    if plan.confidence < confidence_threshold:
        return SemanticKeywordBuildResult(
            status="low_confidence",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_low_confidence",
        )

    if max_keywords < 1:
        raise ValueError("max_keywords must be at least 1")

    keywords: list[str] = []
    seen: set[str] = set()

    for value in plan.retrieval_queries:
        _append_unique(keywords, seen, value)
    for value in plan.metrics:
        _append_unique(keywords, seen, value)
    for value in plan.dimensions:
        _append_unique(keywords, seen, value)
    for item in plan.filters:
        _append_unique(keywords, seen, item.text)
    if plan.time_range is not None:
        _append_unique(keywords, seen, plan.time_range.text)
    if plan.comparison is not None:
        _append_unique(keywords, seen, plan.comparison.text)

    keywords = keywords[:max_keywords]
    if not keywords:
        return SemanticKeywordBuildResult(
            status="empty",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_no_keyword_candidates",
        )

    return SemanticKeywordBuildResult(
        status="used",
        semantic_keywords_used=True,
        semantic_keywords=keywords,
        reason="semantic_keywords_built",
    )
