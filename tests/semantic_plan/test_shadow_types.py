from __future__ import annotations

from app.semantic_plan.shadow.types import (
    ShadowInferenceResult,
    ShadowRuntimeConfig,
    ShadowSemanticPlanRecord,
)


def test_shadow_runtime_config_defaults_to_disabled() -> None:
    cfg = ShadowRuntimeConfig()
    assert cfg.enabled is False
    assert cfg.run_name == "semantic-plan-sft-v1-1"
    assert cfg.fail_closed is True


def test_shadow_record_serializes_valid_result() -> None:
    result = ShadowInferenceResult(
        raw_prediction='{"action":"run_query"}',
        parse_valid=False,
        schema_valid=False,
        semantic_plan=None,
        error="schema validation failed",
        latency_ms=12,
    )
    record = ShadowSemanticPlanRecord.from_result(
        query_id="q-1",
        input="最近7天销售额",
        run_name="semantic-plan-sft-v1-1",
        result=result,
    )
    dumped = record.model_dump()
    assert dumped["query_id"] == "q-1"
    assert dumped["run_name"] == "semantic-plan-sft-v1-1"
    assert dumped["parse_valid"] is False
    assert dumped["schema_valid"] is False
    assert dumped["latency_ms"] == 12
    assert dumped["created_at"]
