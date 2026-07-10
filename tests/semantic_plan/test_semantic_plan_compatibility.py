"""Tests for Semantic Plan compatibility normalizer."""

from __future__ import annotations

import pytest

from app.semantic_plan.compatibility import normalize_semantic_plan_payload


# ---------------------------------------------------------------------------
# Task 1: Compatibility normalizer
# ---------------------------------------------------------------------------


def test_canonical_payload_passes_through():
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "查销售额",
        "metrics": ["销售额"],
        "dimensions": [],
        "filters": [],
        "time_range": None,
        "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
        "missing_slots": [],
        "retrieval_queries": ["销售额"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "canonical",
    }

    result = normalize_semantic_plan_payload(payload, query="查销售额")

    assert result.status == "already_canonical"
    assert result.plan == payload
    assert result.reason == "canonical_payload"
    assert result.raw_keys == sorted(payload.keys())


def test_compact_payload_is_normalized():
    payload = {
        "v": "1.0",
        "a": "run_query",
        "i": "data_query",
        "q": "查销售额",
        "m": ["销售额"],
        "d": ["地区"],
        "f": [{"text": "华东", "operator": "=", "semantic_type": "region"}],
        "rq": ["销售额", "华东"],
        "p": 0.88,
        "e": "compact",
    }

    result = normalize_semantic_plan_payload(payload, query="查销售额")

    assert result.status == "normalized"
    assert result.plan["action"] == "run_query"
    assert result.plan["intent"] == "data_query"
    assert result.plan["metrics"] == ["销售额"]
    assert result.plan["dimensions"] == ["地区"]
    assert result.plan["filters"][0]["text"] == "华东"
    assert result.plan["retrieval_queries"] == ["销售额", "华东"]
    assert result.plan["confidence"] == 0.88
    assert result.plan["reason"] == "compact"


def test_missing_action_is_rejected():
    result = normalize_semantic_plan_payload(
        {"i": "data_query", "m": ["销售额"]},
        query="查销售额",
    )

    assert result.status == "rejected"
    assert result.plan is None
    assert result.reason == "missing_action"


def test_clarification_without_missing_slots_is_rejected():
    result = normalize_semantic_plan_payload(
        {
            "a": "ask_clarification",
            "i": "ambiguous_data_query",
            "q": "查一下这个",
            "p": 0.8,
        },
        query="查一下这个",
    )

    assert result.status == "rejected"
    assert result.plan is None
    assert result.reason == "clarification_missing_slots"


# ---------------------------------------------------------------------------
# Task 2: HFLoRA provider validation
# ---------------------------------------------------------------------------


def _provider():
    from app.semantic_plan.model_provider import HFLoRASemanticPlanProvider

    return HFLoRASemanticPlanProvider(
        base_model_path="/unused/base",
        adapter_path="/unused/adapter",
        max_new_tokens=256,
        device="cpu",
    )


def test_hf_provider_accepts_compact_payload_after_normalization():
    provider = _provider()

    plan = provider._validate_plan_payload(
        {"a": "run_query", "i": "data_query", "q": "查销售额", "m": ["销售额"], "p": 0.9, "e": "ok"},
        query="查销售额",
    )

    assert plan.action == "run_query"
    assert plan.intent == "data_query"
    assert plan.metrics == ["销售额"]
    assert plan.retrieval_queries == ["查销售额"]


def test_hf_provider_rejects_unusable_payload_with_reason():
    provider = _provider()

    with pytest.raises(ValueError, match="semantic_plan_contract_rejected: missing_action"):
        provider._validate_plan_payload({"i": "data_query"}, query="查销售额")
