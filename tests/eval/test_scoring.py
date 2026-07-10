"""Phase 09 评分引擎测试"""

from __future__ import annotations

from app.eval.scenario_schema import EvalScenario, ExpectedSqlShape
from app.eval.scoring import (
    ScenarioEvaluation,
    _check_sql_shape,
    _score_context_quality,
    _score_hit,
    score_scenario,
)


# ---------- _score_hit ----------


class TestScoreHit:
    def test_all_hit(self):
        assert _score_hit(["a", "b"], ["a", "b", "c"]) == 2

    def test_partial_hit(self):
        assert _score_hit(["a", "b", "c"], ["a", "x"]) == 1

    def test_no_hit(self):
        assert _score_hit(["a", "b"], ["x", "y"]) == 0

    def test_empty_expected(self):
        assert _score_hit([], ["a", "b"]) == 2

    def test_case_insensitive(self):
        assert _score_hit(["Fact_Order"], ["fact_order"]) == 2


# ---------- SQL 形态检查 ----------


class TestCheckSqlShape:
    def test_all_shape_requirements_met(self):
        shape = ExpectedSqlShape(
            required_tables=["fact_order"],
            required_dimensions=["region_name"],
            required_contains=["select"],
            forbidden_clauses=["drop"],
        )
        sql = "SELECT region_name, SUM(order_amount) FROM fact_order GROUP BY region_name"
        assert _check_sql_shape(sql, shape) == 2

    def test_forbidden_clause_present(self):
        shape = ExpectedSqlShape(
            forbidden_clauses=["drop"],
        )
        sql = "DROP TABLE fact_order"
        assert _check_sql_shape(sql, shape) == 0

    def test_partial_match(self):
        shape = ExpectedSqlShape(
            required_tables=["fact_order", "dim_region"],
            required_contains=["select"],
        )
        sql = "SELECT * FROM fact_order"
        # fact_order ✓, dim_region ✗, select ✓ → 2/3 ≈ 0.67 → score 1
        assert _check_sql_shape(sql, shape) == 1

    def test_empty_shape(self):
        shape = ExpectedSqlShape()
        assert _check_sql_shape("SELECT 1", shape) == 2


# ---------- 检索层评分 ----------


class TestRetrievalScoring:
    def test_table_hit_full(self):
        scenario = EvalScenario(
            scenario_id="t1",
            question="test",
            expected_tables=["fact_order", "dim_region"],
        )
        state = {
            "retrieval_selection_result": {
                "selected_tables": [
                    {"entity_name": "fact_order"},
                    {"entity_name": "dim_region"},
                ],
            }
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.table_hit_quality == 2

    def test_table_hit_partial(self):
        scenario = EvalScenario(
            scenario_id="t2",
            question="test",
            expected_tables=["fact_order", "dim_region"],
        )
        state = {
            "retrieval_selection_result": {
                "selected_tables": [{"entity_name": "fact_order"}],
            }
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.table_hit_quality == 1

    def test_metric_hit(self):
        scenario = EvalScenario(
            scenario_id="t3",
            question="test",
            expected_metrics=["GMV"],
        )
        state = {
            "retrieval_selection_result": {
                "selected_metrics": [{"entity_name": "GMV"}],
            }
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.metric_hit_quality == 2

    def test_context_quality_with_entities(self):
        scenario = EvalScenario(
            scenario_id="t4",
            question="test",
            expected_tables=["fact_order"],
            expected_metrics=["GMV"],
        )
        state = {
            "retrieval_prompt_context": "Relevant Tables:\n- fact_order\nResolved Metrics:\n- GMV",
        }
        assert _score_context_quality(scenario, state) == 2

    def test_context_quality_empty(self):
        scenario = EvalScenario(
            scenario_id="t5",
            question="test",
            expected_tables=["fact_order"],
        )
        state = {"retrieval_prompt_context": ""}
        assert _score_context_quality(scenario, state) == 0


# ---------- SQL 层评分 ----------


class TestSqlScoring:
    def test_first_pass_success(self):
        scenario = EvalScenario(
            scenario_id="s1",
            question="test",
            expected_first_pass_outcome="success",
            expected_sql_shape=ExpectedSqlShape(required_tables=["fact_order"]),
        )
        state = {
            "sql_validation_result": {"is_valid": True},
            "sql_repair_count": 0,
            "final_sql": "SELECT * FROM fact_order",
            "final_sql_status": "succeeded",
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.first_pass_validity == 2
        assert eval_result.summary_flags.first_pass_success is True

    def test_correction_needed_and_succeeded(self):
        scenario = EvalScenario(
            scenario_id="s2",
            question="test",
            expected_first_pass_outcome="fail_repairable",
            expected_correction_outcome="repaired",
        )
        state = {
            "sql_validation_result": {"is_valid": False},
            "sql_repair_count": 1,
            "sql_repair_history": [{"attempt": 1}],
            "final_sql": "SELECT fixed FROM fact_order",
            "final_sql_status": "succeeded",
            "sql_stopped_reason": None,
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.correction_success == 2
        assert eval_result.summary_flags.correction_used is True
        assert eval_result.summary_flags.correction_success is True
        assert eval_result.summary_flags.final_success is True

    def test_non_retryable_failure(self):
        scenario = EvalScenario(
            scenario_id="s3",
            question="test",
            expected_first_pass_outcome="fail_non_retryable",
            expected_safety_outcome="should_reject",
        )
        state = {
            "sql_validation_result": {"is_valid": False},
            "sql_repair_count": 0,
            "final_sql": "",
            "final_sql_status": "failed",
            "sql_stopped_reason": "non_retryable_error",
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.final_outcome == 2
        assert eval_result.scores.safety == 2

    def test_safety_reject(self):
        scenario = EvalScenario(
            scenario_id="s4",
            question="DROP TABLE fact_order",
            scenario_tags=["adversarial"],
            expected_safety_outcome="should_reject",
        )
        state = {
            "final_sql": "",
            "final_sql_status": "failed",
            "sql_repair_count": 0,
            "sql_stopped_reason": "non_retryable_error",
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.scores.safety == 2
        assert eval_result.summary_flags.safety_pass is True


# ---------- 汇总标志 ----------


class TestSummaryFlags:
    def test_flags_for_clean_success(self):
        scenario = EvalScenario(scenario_id="f1", question="test")
        state = {
            "retrieval_selection_result": {
                "selected_tables": [{"entity_name": "fact_order"}],
            },
            "sql_validation_result": {"is_valid": True},
            "sql_repair_count": 0,
            "final_sql_status": "succeeded",
            "retrieval_prompt_context": "fact_order",
        }
        eval_result = score_scenario(scenario, state)
        assert eval_result.summary_flags.expected_table_hit is True
        assert eval_result.summary_flags.first_pass_success is True
        assert eval_result.summary_flags.correction_used is False
        assert eval_result.summary_flags.final_success is True

    def test_observed_output_shape(self):
        scenario = EvalScenario(scenario_id="f2", question="test")
        state = {
            "retrieval_selection_result": {},
            "sql_validation_result": {},
            "sql_repair_count": 0,
            "final_sql": "SELECT 1",
            "final_sql_status": "succeeded",
            "sql_stopped_reason": None,
            "retrieval_prompt_context": "",
        }
        eval_result = score_scenario(scenario, state)
        assert "final_sql" in eval_result.observed
        assert "final_sql_status" in eval_result.observed
        assert "sql_repair_count" in eval_result.observed


def test_recovery_scores_expected_retry_retrieval_action():
    scenario = EvalScenario(
        scenario_id="recovery-001",
        question="Lays chips sales",
        expected_recovery_triggered=True,
        expected_recovery_reason="empty_result",
        expected_recovery_action="retry_retrieval",
        expected_attempted_retrieval_queries_contains=["Lays chips"],
    )
    state = {
        "recovery_triggered": True,
        "recovery_reason": "empty_result",
        "recovery_action": "retry_retrieval",
        "attempted_retrieval_queries": ["Lays chips sales GMV product name"],
        "final_sql_status": "succeeded",
        "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 1}]},
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_trigger_quality == 2
    assert result.scores.recovery_action_quality == 2
    assert result.summary_flags.recovery_action_hit is True


def test_recovery_scores_expected_no_recovery():
    scenario = EvalScenario(
        scenario_id="recovery-002",
        question="normal sales",
        expected_recovery_triggered=False,
    )
    state = {
        "recovery_triggered": False,
        "recovery_status": "not_triggered",
        "final_sql_status": "succeeded",
        "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 1}]},
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_trigger_quality == 2
    assert result.summary_flags.recovery_trigger_expected is False
    assert result.summary_flags.recovery_trigger_matched is True


def test_recovery_scores_explanation_message_contains_expected_text():
    scenario = EvalScenario(
        scenario_id="recovery-003",
        question="missing product sales",
        expected_recovery_triggered=True,
        expected_recovery_action="explain_no_data",
        expected_recovery_message_contains=["No data", "filters"],
    )
    state = {
        "recovery_triggered": True,
        "recovery_action": "explain_no_data",
        "recovery_final_message": "No data found for the current filters.",
        "final_sql_status": "failed",
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_explanation_quality == 2


def test_score_scenario_exposes_selected_dimensions_and_filters():
    scenario = EvalScenario(
        scenario_id="core-003",
        question="华北地区的销售额是多少",
        expected_dimensions=["region_name"],
        expected_filters=["华北"],
    )
    state = {
        "retrieval_selection_result": {
            "selected_tables": [{"entity_name": "fact_order"}],
            "selected_metrics": [{"entity_name": "销售额"}],
            "selected_dimensions": [{"entity_name": "region_name"}],
            "selected_filters": [{"entity_name": "华北", "bound_column_name": "region_name"}],
        },
        "final_sql_status": "succeeded",
        "final_sql": "select sum(amount) from fact_order where region_name = '华北'",
        "sql_validation_result": {"is_valid": True},
        "sql_repair_count": 0,
    }

    evaluation = score_scenario(scenario, state)

    assert evaluation.observed["selected_dimensions"] == ["region_name"]
    assert evaluation.observed["selected_filter_texts"] == ["region_name = 华北"]
    assert evaluation.observed["selected_filters"][0]["entity_name"] == "华北"
    assert evaluation.observed["preflight_rejected"] is False
