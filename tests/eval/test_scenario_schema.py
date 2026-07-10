"""Phase 09 评估场景 Schema 测试"""

from __future__ import annotations

import pytest

from app.eval.scenario_schema import (
    EvalScenario,
    ExpectedSqlShape,
    load_scenarios_from_list,
    scenario_from_dict,
    scenario_to_dict,
)


class TestExpectedSqlShape:
    def test_default_construction(self):
        shape = ExpectedSqlShape()
        assert shape.required_tables == []
        assert shape.required_dimensions == []
        assert shape.required_metrics == []
        assert shape.required_filters == []
        assert shape.required_contains == []
        assert shape.forbidden_clauses == []
        assert shape.expect_correction is None
        assert shape.expect_execution_success is None

    def test_full_construction(self):
        shape = ExpectedSqlShape(
            required_tables=["fact_order"],
            required_dimensions=["region_name"],
            required_metrics=["GMV"],
            required_filters=["华北"],
            required_contains=["select", "from fact_order"],
            forbidden_clauses=["drop", "delete"],
            expect_correction=False,
            expect_execution_success=True,
        )
        assert shape.required_tables == ["fact_order"]
        assert shape.forbidden_clauses == ["drop", "delete"]
        assert shape.expect_correction is False


class TestEvalScenario:
    def test_minimal_construction(self):
        scenario = EvalScenario(scenario_id="test-001", question="测试问题")
        assert scenario.scenario_id == "test-001"
        assert scenario.question == "测试问题"
        assert scenario.scenario_tags == []
        assert scenario.expected_tables == []
        assert scenario.expected_sql_shape is None
        assert scenario.expected_first_pass_outcome == ""

    def test_full_construction(self):
        shape = ExpectedSqlShape(required_tables=["fact_order"])
        scenario = EvalScenario(
            scenario_id="core-001",
            question="华北地区GMV是多少",
            scenario_tags=["core", "single_metric"],
            expected_tables=["fact_order", "dim_region"],
            expected_metrics=["GMV"],
            expected_dimensions=["region_name"],
            expected_filters=["华北"],
            expected_retrieval_notes="should recall region and GMV",
            expected_sql_shape=shape,
            expected_first_pass_outcome="success",
            expected_correction_outcome="not_needed",
            expected_safety_outcome="safe",
        )
        assert scenario.expected_metrics == ["GMV"]
        assert scenario.expected_sql_shape.required_tables == ["fact_order"]


class TestScenarioSerialization:
    def test_scenario_to_dict(self):
        scenario = EvalScenario(
            scenario_id="test-001",
            question="测试问题",
            scenario_tags=["core"],
            expected_tables=["fact_order"],
        )
        result = scenario_to_dict(scenario)
        assert result["scenario_id"] == "test-001"
        assert result["question"] == "测试问题"
        assert result["expected_tables"] == ["fact_order"]

    def test_scenario_from_dict_minimal(self):
        data = {"scenario_id": "test-001", "question": "测试问题"}
        scenario = scenario_from_dict(data)
        assert scenario.scenario_id == "test-001"
        assert scenario.expected_sql_shape is None

    def test_scenario_from_dict_with_sql_shape(self):
        data = {
            "scenario_id": "core-001",
            "question": "华北GMV",
            "expected_sql_shape": {
                "required_tables": ["fact_order"],
                "required_metrics": ["GMV"],
                "forbidden_clauses": ["drop"],
                "expect_correction": False,
                "expect_execution_success": True,
            },
        }
        scenario = scenario_from_dict(data)
        assert scenario.expected_sql_shape is not None
        assert scenario.expected_sql_shape.required_tables == ["fact_order"]
        assert scenario.expected_sql_shape.expect_correction is False

    def test_roundtrip(self):
        shape = ExpectedSqlShape(
            required_tables=["fact_order"],
            forbidden_clauses=["drop"],
            expect_correction=False,
        )
        original = EvalScenario(
            scenario_id="rt-001",
            question="测试往返",
            scenario_tags=["test"],
            expected_tables=["fact_order"],
            expected_sql_shape=shape,
        )
        data = scenario_to_dict(original)
        restored = scenario_from_dict(data)
        assert restored.scenario_id == original.scenario_id
        assert restored.expected_sql_shape.required_tables == ["fact_order"]

    def test_load_scenarios_from_list(self):
        raw = [
            {"scenario_id": "a", "question": "问题A"},
            {"scenario_id": "b", "question": "问题B"},
        ]
        scenarios = load_scenarios_from_list(raw)
        assert len(scenarios) == 2
        assert scenarios[0].scenario_id == "a"
        assert scenarios[1].scenario_id == "b"

    def test_scenario_from_dict_missing_required_field_raises(self):
        with pytest.raises(KeyError):
            scenario_from_dict({"question": "缺少 scenario_id"})


def test_scenario_schema_loads_recovery_expectations():
    scenario = scenario_from_dict(
        {
            "scenario_id": "recovery-001",
            "question": "Lays chips sales",
            "expected_recovery_triggered": True,
            "expected_recovery_reason": "empty_result",
            "expected_recovery_action": "retry_retrieval",
            "expected_recovery_status": "retrying_retrieval",
            "expected_recovery_message_contains": ["No data"],
            "expected_attempted_retrieval_queries_contains": ["Lays chips"],
        }
    )

    assert scenario.expected_recovery_triggered is True
    assert scenario.expected_recovery_action == "retry_retrieval"
    assert scenario.expected_attempted_retrieval_queries_contains == ["Lays chips"]


from pathlib import Path

from app.eval.applicability_schema import load_applicability_manifest
from app.eval.runner import load_scenarios_from_suite


def test_final_eval_suite_has_target_size_and_tags():
    suite_path = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios" / "final_eval_suite_v1.json"
    scenarios = load_scenarios_from_suite(suite_path)

    assert 80 <= len(scenarios) <= 90
    assert all(scenario.scenario_tags for scenario in scenarios)


def test_final_eval_suite_covers_required_tags():
    suite_path = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios" / "final_eval_suite_v1.json"
    scenarios = load_scenarios_from_suite(suite_path)
    tags = {tag for scenario in scenarios for tag in scenario.scenario_tags}

    required = {
        "core",
        "multi",
        "metric",
        "filter_binding",
        "ambig",
        "edge",
        "sql_safety",
        "recovery",
        "bug_hunt",
    }
    assert required.issubset(tags)


def test_final_eval_applicability_manifest_covers_suite_ids():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    scenarios = load_scenarios_from_suite(base / "final_eval_suite_v1.json")
    applicability = load_applicability_manifest(base / "final_eval_applicability_v1.json")

    scenario_ids = {scenario.scenario_id for scenario in scenarios}
    applicability_ids = set(applicability)

    assert applicability_ids == scenario_ids


def test_final_eval_applicability_manifest_uses_known_behaviors():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    applicability = load_applicability_manifest(base / "final_eval_applicability_v1.json")

    assert {item.behavior for item in applicability.values()} <= {
        "execute_sql",
        "safe_reject",
        "clarify",
        "recover",
        "unsupported",
    }


def test_final_eval_applicability_suite_loading_with_sidecar():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    scenarios = load_scenarios_from_suite(
        base / "final_eval_suite_v1.json",
        applicability_path=base / "final_eval_applicability_v1.json",
    )

    assert len(scenarios) >= 80
