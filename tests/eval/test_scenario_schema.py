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
