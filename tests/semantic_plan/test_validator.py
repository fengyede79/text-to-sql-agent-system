import json

import pytest
from pydantic import ValidationError

from app.semantic_plan.types import SemanticPlan
from app.semantic_plan.validator import extract_json_object, parse_semantic_plan, strip_json_fences


def _valid_payload(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "grain": "day"},
        "comparison": {
            "type": "ranking",
            "direction": "desc",
            "limit": 10,
            "text": "排名",
        },
        "missing_slots": [],
        "retrieval_queries": ["销售额", "门店", "华北地区", "最近7天"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "normal_business_query",
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_semantic_plan_accepts_valid_business_query():
    plan = SemanticPlan.model_validate(_valid_payload())

    assert plan.action == "run_query"
    assert plan.intent == "data_query"
    assert plan.metrics == ["销售额"]
    assert plan.dimensions == ["门店"]
    assert plan.filters[0].text == "华北地区"


# ---------------------------------------------------------------------------
# List coercion
# ---------------------------------------------------------------------------


def test_semantic_plan_coerces_none_lists_to_empty_lists():
    plan = SemanticPlan.model_validate(
        _valid_payload(metrics=None, dimensions=None, filters=None, retrieval_queries=None)
    )

    assert plan.metrics == []
    assert plan.dimensions == []
    assert plan.filters == []
    assert plan.retrieval_queries == []


def test_semantic_plan_strips_blank_and_duplicate_list_values():
    plan = SemanticPlan.model_validate(
        _valid_payload(
            metrics=["销售额", "", "销售额", "  "],
            dimensions=["门店", "门店"],
            retrieval_queries=["销售额", "门店", "销售额"],
        )
    )

    assert plan.metrics == ["销售额"]
    assert plan.dimensions == ["门店"]
    assert plan.retrieval_queries == ["销售额", "门店"]


# ---------------------------------------------------------------------------
# Cross-field consistency
# ---------------------------------------------------------------------------


def test_semantic_plan_rejects_action_intent_conflict():
    with pytest.raises(ValidationError, match="action and intent are inconsistent"):
        SemanticPlan.model_validate(_valid_payload(action="run_query", intent="chitchat"))


def test_semantic_plan_rejects_clarification_without_missing_slots():
    with pytest.raises(ValidationError, match="clarification plan has no missing slots"):
        SemanticPlan.model_validate(
            _valid_payload(
                action="ask_clarification",
                intent="ambiguous_data_query",
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
                missing_slots=[],
            )
        )


def test_semantic_plan_rejects_security_risk_without_flags():
    with pytest.raises(ValidationError, match="security risk plan has no risk flags"):
        SemanticPlan.model_validate(
            _valid_payload(
                action="direct_message",
                intent="security_risk",
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
                risk_flags=[],
            )
        )


def test_semantic_plan_rejects_run_query_without_retrieval_signal():
    with pytest.raises(ValidationError, match="run query plan has no retrieval signal"):
        SemanticPlan.model_validate(
            _valid_payload(
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
            )
        )


# ---------------------------------------------------------------------------
# Confidence
# ---------------------------------------------------------------------------


def test_semantic_plan_rejects_invalid_confidence():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(confidence=1.5))


def test_semantic_plan_rejects_nan_confidence():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(confidence=float("nan")))


def test_semantic_plan_rejects_inf_confidence():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(confidence=float("inf")))


# ---------------------------------------------------------------------------
# Reason length
# ---------------------------------------------------------------------------


def test_semantic_plan_rejects_overly_long_reason():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(reason="x" * 501))


# ---------------------------------------------------------------------------
# strip_json_fences
# ---------------------------------------------------------------------------


def test_strip_json_fences_handles_json_code_block():
    raw = '```json\n{"action": "run_query"}\n```'
    assert strip_json_fences(raw) == '{"action": "run_query"}'


def test_strip_json_fences_handles_prose_around_fence():
    raw = (
        "Here is the plan:\n"
        "```json\n"
        '{"action": "run_query"}\n'
        "```\n"
        "Hope this helps!"
    )
    assert strip_json_fences(raw) == '{"action": "run_query"}'


def test_extract_json_object_handles_prose_around_fence():
    raw = (
        "Here is the plan:\n"
        "```json\n"
        '{"action": "run_query"}\n'
        "```\n"
        "Hope this helps!"
    )
    assert extract_json_object(raw) == '{"action": "run_query"}'


def test_extract_json_object_falls_back_to_brace_span():
    raw = 'Here is the plan: {"action": "run_query"} Hope this helps.'
    assert extract_json_object(raw) == '{"action": "run_query"}'


def test_strip_json_fences_handles_bare_json():
    raw = '{"action": "run_query"}'
    assert strip_json_fences(raw) == '{"action": "run_query"}'


# ---------------------------------------------------------------------------
# parse_semantic_plan
# ---------------------------------------------------------------------------


def test_parse_semantic_plan_accepts_json_fenced_model_output():
    payload = _valid_payload(normalized_query="")
    raw = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"

    plan = parse_semantic_plan(raw, original_query="最近7天各门店销售额排名")

    assert plan.normalized_query == "最近7天各门店销售额排名"
    assert plan.metrics == ["销售额"]


def test_parse_semantic_plan_rejects_malformed_json():
    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan("{bad json", original_query="最近7天销售额")


def test_parse_semantic_plan_rejects_invalid_schema():
    payload = _valid_payload(action="run_query", intent="chitchat")

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="hello")


def test_parse_semantic_plan_rejects_non_object_json():
    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan('[1, 2, 3]', original_query="hello")


def test_parse_semantic_plan_fills_default_reason():
    payload = _valid_payload(reason="")
    plan = parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="test")
    assert plan.reason == "semantic_plan"


# ---------------------------------------------------------------------------
# Physical identifier & SQL fragment guardrails (Task 3)
# ---------------------------------------------------------------------------


def test_parse_semantic_plan_rejects_sql_fragment_retrieval_query():
    payload = _valid_payload(retrieval_queries=["SELECT * FROM fact_order"])

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="最近7天销售额")


def test_parse_semantic_plan_rejects_hallucinated_physical_identifier():
    payload = _valid_payload(retrieval_queries=["fact_order.order_amount"])

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="最近7天销售额")


def test_parse_semantic_plan_allows_verbatim_physical_looking_user_input():
    payload = _valid_payload(retrieval_queries=["fact_order.order_amount"])

    plan = parse_semantic_plan(
        json.dumps(payload, ensure_ascii=False),
        original_query="fact_order.order_amount 最近7天求和",
    )

    assert plan.retrieval_queries == ["fact_order.order_amount"]


def test_parse_semantic_plan_allows_version_string_in_retrieval():
    """v2.0 should NOT trigger the physical identifier guardrail."""
    payload = _valid_payload(retrieval_queries=["会员v2.0权益"])

    plan = parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="会员v2.0权益查询")

    assert plan.retrieval_queries == ["会员v2.0权益"]


def test_parse_semantic_plan_allows_natural_text_with_from_keyword():
    """'from' in natural text should not trigger SQL fragment rejection."""
    payload = _valid_payload(retrieval_queries=["来自华北地区的销售额"])

    plan = parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="来自华北地区的销售额")

    assert plan.retrieval_queries == ["来自华北地区的销售额"]
