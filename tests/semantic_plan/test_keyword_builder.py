import pytest

from app.semantic_plan.keyword_builder import build_semantic_keywords
from app.semantic_plan.types import SemanticPlan
from app.semantic_plan.validator import extract_json_object


def _plan(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天华北地区各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "grain": "day"},
        "comparison": {"type": "ranking", "direction": "desc", "limit": 10, "text": "排名"},
        "missing_slots": [],
        "retrieval_queries": ["门店销售额排名", "销售额"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "normal_business_query",
    }
    payload.update(overrides)
    return SemanticPlan.model_validate(payload)


def test_build_semantic_keywords_uses_expected_order_and_dedupes():
    result = build_semantic_keywords(_plan(), confidence_threshold=0.75, max_keywords=16)

    assert result.semantic_keywords_used is True
    assert result.status == "used"
    assert result.semantic_keywords == [
        "门店销售额排名",
        "销售额",
        "门店",
        "华北地区",
        "最近7天",
        "排名",
    ]


def test_build_semantic_keywords_rejects_low_confidence():
    result = build_semantic_keywords(
        _plan(confidence=0.5),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "low_confidence"
    assert result.semantic_keywords == []


def test_build_semantic_keywords_rejects_non_run_action():
    result = build_semantic_keywords(
        _plan(
            action="ask_clarification",
            intent="ambiguous_data_query",
            metrics=[],
            dimensions=[],
            filters=[],
            time_range=None,
            comparison=None,
            retrieval_queries=[],
            missing_slots=["metric"],
        ),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "invalid_action"


def test_build_semantic_keywords_caps_max_keywords():
    result = build_semantic_keywords(
        _plan(
            retrieval_queries=["a", "b", "c", "d"],
            metrics=["e"],
            dimensions=["f"],
        ),
        confidence_threshold=0.75,
        max_keywords=3,
    )

    assert result.semantic_keywords == ["a", "b", "c"]


def test_build_semantic_keywords_reports_empty_candidates():
    result = build_semantic_keywords(
        _plan(
            retrieval_queries=[],
            metrics=[],
            dimensions=[],
            filters=[],
            time_range={"text": " "},
            comparison={"type": "none", "text": " "},
        ),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "empty"


def test_build_semantic_keywords_rejects_invalid_max_keywords():
    with pytest.raises(ValueError, match="max_keywords must be at least 1"):
        build_semantic_keywords(_plan(), confidence_threshold=0.75, max_keywords=0)

    with pytest.raises(ValueError, match="max_keywords must be at least 1"):
        build_semantic_keywords(_plan(), confidence_threshold=0.75, max_keywords=-1)


def test_build_semantic_keywords_does_not_mutate_plan():
    plan = _plan()
    original_metrics = list(plan.metrics)

    build_semantic_keywords(plan, confidence_threshold=0.75, max_keywords=16)

    assert plan.metrics == original_metrics
