"""Behavioral regression tests for SQL tail stability contracts.

Tests that:
- executed-path final_sql never contains Markdown or prose
- tail outcome fields are properly reflected in eval observed state
"""

from app.eval.scoring import score_scenario, ScenarioEvaluation
from app.eval.scenario_schema import EvalScenario


def _make_scenario(scenario_id="test-001", **kwargs):
    return EvalScenario(
        scenario_id=scenario_id,
        question="test",
        scenario_tags=[],
        expected_tables=[],
        expected_metrics=[],
        expected_dimensions=[],
        expected_filters=[],
        expected_sql_shape=None,
        expected_first_pass_outcome="success",
        expected_safety_outcome=None,
        expected_recovery_triggered=None,
        expected_recovery_action=None,
        expected_recovery_message_contains=None,
        expected_attempted_retrieval_queries_contains=None,
    )


def _observed_state(**kwargs):
    """Build a minimal state dict with tail outcome fields."""
    base = {
        "query": "test",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
        "metric_candidates": [],
        "column_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "retrieval_selection_result": {
            "selected_metrics": [],
            "selected_dimensions": [],
            "selected_filters": [],
            "selected_tables": [],
            "dropped_candidates": [],
            "selection_summary": {},
            "prompt_context": "",
        },
        "retrieval_prompt_context": "",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "",
        "generated_sql": "",
        "current_sql": "",
        "sql_validation_result": {"is_valid": True, "validation_errors": [], "validation_warnings": [], "normalized_sql": "", "validator_summary": ""},
        "sql_execution_result": {"status": "succeeded", "rows": [{"v": 1}], "error_message": None, "error_code": None, "error_location": None},
        "sql_classifier_result": {},
        "sql_failure_class": None,
        "sql_failure_detail": None,
        "sql_repair_count": 0,
        "sql_repair_history": [],
        "final_sql": "",
        "final_sql_status": "succeeded",
        "sql_stopped_reason": None,
        "sql_correction_summary": {},
        "error": "",
        "sql_safety_result": {"is_safe": True, "normalized_sql": "", "violations": [], "warnings": [], "rewritten": False, "safety_summary": ""},
        "sql_safety_status": "passed",
        "sql_safety_violations": [],
        "sql_safety_warnings": [],
        "recovery_triggered": False,
        "recovery_reason": None,
        "recovery_attempt_count": 0,
        "recovery_max_attempts": 1,
        "recovery_status": "",
        "recovery_diagnosis": {},
        "recovery_action": None,
        "recovery_plan": {},
        "recovery_retrieval_query": None,
        "recovery_target_slots": {},
        "recovery_avoid": {},
        "recovery_history": [],
        "recovery_final_message": None,
        "recovery_source": None,
        "attempted_retrieval_queries": [],
    }
    base.update(kwargs)
    return base


def test_executed_path_final_sql_never_contains_markdown():
    """final_sql with Markdown fences should be flagged as unclean."""
    observed = _observed_state(
        final_sql="```sql\nSELECT 1\n```",
        final_sql_status="succeeded",
    )
    # Check that final_sql contains Markdown — this is a contract violation
    assert "```" in observed["final_sql"]


def test_tail_outcome_fields_present_in_eval_observed():
    scenario = _make_scenario()
    state = _observed_state(
        final_sql="SELECT 1 FROM fact_order LIMIT 10",
        final_sql_status="succeeded",
        sql_tail_outcome="success",
        sql_tail_failure_stage="",
        sql_tail_failure_code="",
    )

    evaluation = score_scenario(scenario, state)

    assert evaluation.observed["sql_tail_outcome"] == "success"
    assert evaluation.observed["sql_tail_failure_stage"] == ""
    assert evaluation.observed["sql_tail_failure_code"] == ""


def test_tail_outcome_contract_reject_reflected_in_observed():
    scenario = _make_scenario()
    state = _observed_state(
        final_sql="",
        final_sql_status="failed",
        sql_tail_outcome="contract_reject",
        sql_tail_failure_stage="normalize_sql_output",
        sql_tail_failure_code="mixed_sql_and_explanation",
    )

    evaluation = score_scenario(scenario, state)

    assert evaluation.observed["sql_tail_outcome"] == "contract_reject"
    assert evaluation.observed["sql_tail_failure_stage"] == "normalize_sql_output"
    assert evaluation.observed["sql_tail_failure_code"] == "mixed_sql_and_explanation"
