from __future__ import annotations

from app.semantic_plan.shadow.backends import DisabledShadowBackend, FixtureShadowBackend
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowRuntimeConfig


VALID_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {
        "type": "none",
        "direction": None,
        "limit": None,
        "text": "",
    },
    "missing_slots": [],
    "retrieval_queries": ["销售额", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


def test_disabled_backend_returns_non_fatal_record() -> None:
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=False),
        backend=DisabledShadowBackend(),
    )
    record = runner.run(query_id="q-1", input_text="最近7天销售额")
    assert record.parse_valid is False
    assert record.schema_valid is False
    assert record.error == "shadow disabled"


def test_fixture_backend_validates_schema() -> None:
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=FixtureShadowBackend(raw_prediction=VALID_PLAN),
    )
    record = runner.run(query_id="q-2", input_text="最近7天销售额")
    assert record.parse_valid is True
    assert record.schema_valid is True
    assert record.semantic_plan is not None
    assert record.semantic_plan["metrics"] == ["销售额"]


def test_runner_contains_backend_exceptions() -> None:
    class BrokenBackend:
        def predict(self, input_text: str) -> str:
            raise RuntimeError("boom")

    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=BrokenBackend(),
    )
    record = runner.run(query_id="q-3", input_text="最近7天销售额")
    assert record.parse_valid is False
    assert record.schema_valid is False
    assert "boom" in record.error


def test_model_backend_reports_missing_dependencies_without_import_time_failure() -> None:
    from app.semantic_plan.shadow.backends import ModelShadowBackend

    backend = ModelShadowBackend(
        base_model_path="missing-base",
        adapter_path="missing-adapter",
        max_new_tokens=16,
    )
    try:
        backend.predict("最近7天销售额")
    except RuntimeError as exc:
        assert "shadow model backend unavailable" in str(exc) or "not found" in str(exc)
