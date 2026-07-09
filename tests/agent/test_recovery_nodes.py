import asyncio

from app.agent.nodes.check_recovery import check_recovery
from app.agent.recovery_types import RecoveryTriggerReason, should_trigger_recovery


class _Runtime:
    def __init__(self):
        self.messages = []
        self.context = {}

    @property
    def stream_writer(self):
        return self.messages.append


def test_recovery_trigger_detects_failed_final_sql():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "failed",
            "sql_stopped_reason": "repeated_non_progress",
            "sql_execution_result": {"status": "failed", "rows": []},
        }
    )

    assert reason == RecoveryTriggerReason.REPEATED_NON_PROGRESS


def test_recovery_trigger_detects_empty_success_result():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": []},
        }
    )

    assert reason == RecoveryTriggerReason.EMPTY_RESULT


def test_recovery_trigger_skips_normal_non_empty_result():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 10}]},
        }
    )

    assert reason is None


def test_check_recovery_writes_not_triggered_state_for_normal_result():
    result = asyncio.run(
        check_recovery(
            {
                "final_sql_status": "succeeded",
                "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 10}]},
            },
            _Runtime(),
        )
    )

    assert result["recovery_triggered"] is False
    assert result["recovery_status"] == "not_triggered"


from unittest.mock import patch

from app.agent.nodes.diagnose_recovery import diagnose_recovery


def test_diagnose_recovery_escalates_invalid_local_output_to_large_plan():
    state = {
        "query": "Lays chips sales",
        "recovery_triggered": True,
        "recovery_reason": "empty_result",
        "recovery_attempt_count": 0,
        "sql_execution_result": {"status": "succeeded", "rows": []},
        "retrieval_prompt_context": "Resolved Filters:\n- none",
        "current_sql": "select sum(order_amount) from fact_order",
    }
    calls = []

    class _Chain:
        async def ainvoke(self, payload):
            calls.append(payload)
            if len(calls) == 1:
                return {"bad": "payload"}
            return {
                "action": "retry_retrieval",
                "diagnosis": "The first retrieval did not resolve the product.",
                "confidence": 0.86,
                "retrieval_query": "Lays chips sales GMV product name",
                "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"], "dimensions": [], "time_range": None, "region": None},
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }

    async def _run():
        with patch("app.agent.nodes.diagnose_recovery._build_local_observer_chain", return_value=_Chain()), patch(
            "app.agent.nodes.diagnose_recovery._build_large_planner_chain", return_value=_Chain()
        ):
            return await diagnose_recovery(state, _Runtime())

    result = asyncio.run(_run())

    assert result["recovery_action"] == "retry_retrieval"
    assert result["recovery_source"] == "large_fallback"
    assert result["recovery_retrieval_query"] == "Lays chips sales GMV product name"


from app.agent.nodes.prepare_recovery_retrieval import prepare_recovery_retrieval


def test_prepare_recovery_retrieval_clears_old_candidates_and_sets_active_query():
    state = {
        "query": "Lays chips sales",
        "keywords": [],
        "retrieved_column_infos": ["old_col"],
        "retrieved_metric_infos": ["old_metric"],
        "retrieved_value_infos": ["old_value"],
        "column_candidates": ["old_cc"],
        "metric_candidates": ["old_mc"],
        "value_candidates": ["old_vc"],
        "table_candidates": ["old_tc"],
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips sales GMV product name",
            "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"]},
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["active_query"] == "Lays chips sales GMV product name"
    assert result["keywords"] == ["Lays", "chips", "sales", "GMV", "product", "name"]
    assert result["retrieved_column_infos"] == []
    assert result["retrieved_metric_infos"] == []
    assert result["retrieved_value_infos"] == []
    assert result["column_candidates"] == []
    assert result["metric_candidates"] == []
    assert result["value_candidates"] == []
    assert result["table_candidates"] == []


from app.agent.nodes.finalize_recovery import finalize_recovery


def test_finalize_recovery_explains_no_data():
    state = {
        "query": "Lays chips sales",
        "recovery_triggered": True,
        "recovery_action": "explain_no_data",
        "recovery_plan": {"user_message": "No sales data found for Lays chips in the current period."},
        "recovery_attempt_count": 1,
        "recovery_reason": "empty_result",
    }

    result = asyncio.run(finalize_recovery(state, _Runtime()))

    assert result["recovery_status"] == "finalized"
    assert result["recovery_final_message"] == "No sales data found for Lays chips in the current period."
    assert result["error"] == ""


def test_finalize_recovery_falls_back_when_no_user_message():
    state = {
        "query": "Lays chips sales",
        "recovery_triggered": True,
        "recovery_action": "stop",
        "recovery_plan": {},
        "recovery_attempt_count": 1,
        "recovery_reason": "empty_result",
    }

    result = asyncio.run(finalize_recovery(state, _Runtime()))

    assert result["recovery_status"] == "finalized"
    assert "No data" in result["recovery_final_message"]


def test_finalize_recovery_preserves_existing_tail_outcome():
    """When sql_tail_outcome is already set (e.g. safe_reject), it should be preserved."""
    state = {
        "query": "删除所有订单",
        "recovery_triggered": True,
        "recovery_action": "stop",
        "recovery_plan": {},
        "recovery_attempt_count": 1,
        "recovery_reason": "sql_execution_failed",
        "sql_tail_outcome": "safe_reject",
    }

    result = asyncio.run(finalize_recovery(state, _Runtime()))

    assert result["sql_tail_outcome"] == "safe_reject"


def test_finalize_recovery_sets_recovery_exhausted_by_default():
    state = {
        "query": "test",
        "recovery_triggered": True,
        "recovery_action": "stop",
        "recovery_plan": {},
        "recovery_attempt_count": 1,
        "recovery_reason": "empty_result",
    }

    result = asyncio.run(finalize_recovery(state, _Runtime()))

    assert result["sql_tail_outcome"] == "recovery_exhausted"


def test_diagnose_recovery_does_not_increment_action_count():
    state = {
        "query": "Lays chips sales",
        "recovery_triggered": True,
        "recovery_reason": "empty_result",
        "recovery_attempt_count": 0,
        "sql_execution_result": {"status": "succeeded", "rows": []},
        "retrieval_prompt_context": "Resolved Filters:\n- none",
        "current_sql": "select sum(order_amount) from fact_order",
    }
    calls = []

    class _Chain:
        async def ainvoke(self, payload):
            calls.append(payload)
            if len(calls) == 1:
                return {"bad": "payload"}
            return {
                "action": "retry_retrieval",
                "diagnosis": "The first retrieval did not resolve the product.",
                "confidence": 0.86,
                "retrieval_query": "Lays chips sales GMV product name",
                "target_slots": {
                    "metrics": ["GMV"],
                    "filters": ["Lays chips"],
                    "dimensions": [],
                    "time_range": None,
                    "region": None,
                },
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }

    async def _run():
        with patch("app.agent.nodes.diagnose_recovery._build_local_observer_chain", return_value=_Chain()), patch(
            "app.agent.nodes.diagnose_recovery._build_large_planner_chain", return_value=_Chain()
        ):
            return await diagnose_recovery(state, _Runtime())

    result = asyncio.run(_run())

    assert result["recovery_action"] == "retry_retrieval"
    assert result["recovery_attempt_count"] == 0


def test_check_recovery_does_not_trigger_when_budget_exhausted():
    result = asyncio.run(
        check_recovery(
            {
                "final_sql_status": "succeeded",
                "sql_execution_result": {"status": "succeeded", "rows": []},
                "recovery_attempt_count": 1,
                "recovery_max_attempts": 1,
            },
            _Runtime(),
        )
    )

    assert result["recovery_triggered"] is False
    assert result["recovery_status"] == "budget_exhausted"
    assert result["recovery_reason"] == "recovery_budget_exhausted"


def test_prepare_recovery_retrieval_records_attempted_query_and_increments_count():
    state = {
        "query": "Lays chips sales",
        "keywords": [],
        "retrieved_column_infos": ["old_col"],
        "retrieved_metric_infos": ["old_metric"],
        "retrieved_value_infos": ["old_value"],
        "column_candidates": ["old_cc"],
        "metric_candidates": ["old_mc"],
        "value_candidates": ["old_vc"],
        "table_candidates": ["old_tc"],
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "attempted_retrieval_queries": [],
        "recovery_reason": "empty_result",
        "recovery_diagnosis": {"issue_type": "retrieval_miss"},
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips sales GMV product name",
            "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"]},
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["recovery_attempt_count"] == 1
    assert result["attempted_retrieval_queries"] == ["Lays chips sales GMV product name"]
    assert result["recovery_history"][0]["action"] == "retry_retrieval"
    assert result["recovery_history"][0]["retrieval_query"] == "Lays chips sales GMV product name"


def test_prepare_recovery_retrieval_does_not_duplicate_consecutive_query():
    state = {
        "query": "Lays chips sales",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "column_candidates": [],
        "metric_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "attempted_retrieval_queries": ["Lays chips sales GMV product name"],
        "recovery_reason": "empty_result",
        "recovery_diagnosis": {},
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips sales GMV product name",
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["attempted_retrieval_queries"] == ["Lays chips sales GMV product name"]


from app.agent.nodes.prepare_recovery_regeneration import prepare_recovery_regeneration


def test_prepare_recovery_regeneration_increments_count_and_preserves_context():
    state = {
        "query": "Lays chips sales",
        "table_infos": [{"name": "fact_order", "columns": []}],
        "metric_infos": [{"name": "GMV", "description": "sales", "relevant_columns": [], "alias": []}],
        "retrieval_prompt_context": "Resolved Metrics:\n- GMV",
        "current_sql": "select bad_column from fact_order",
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "recovery_reason": "sql_execution_failed",
        "recovery_diagnosis": {"issue_type": "bad_column"},
        "recovery_avoid": {"wrong_fields": ["bad_column"], "wrong_tables": [], "wrong_values": []},
        "recovery_plan": {
            "action": "regenerate_sql",
            "diagnosis": "The selected field is invalid.",
        },
        "sql_stopped_reason": "repeated_non_progress",
        "sql_failure_detail": "Unknown column bad_column",
        "error": "Unknown column bad_column",
    }

    result = asyncio.run(prepare_recovery_regeneration(state, _Runtime()))

    assert result["recovery_attempt_count"] == 1
    assert result["recovery_status"] == "regenerating_sql"
    assert result["sql_stopped_reason"] is None
    assert result["sql_failure_detail"] is None
    assert result["error"] == ""
    assert result["table_infos"] == state["table_infos"]
    assert result["recovery_history"][0]["action"] == "regenerate_sql"


def test_generate_sql_prompt_receives_recovery_context():
    from unittest.mock import patch

    from app.agent.nodes.generate_sql import generate_sql

    captured = {}

    class _Prompt:
        def __init__(self, template, input_variables):
            captured["input_variables"] = input_variables

        def __or__(self, other):
            return self

        async def ainvoke(self, payload):
            captured["payload"] = payload
            return "select order_amount from fact_order limit 100"

    state = {
        "query": "Lays chips sales",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-06", "weekday": "Monday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8"},
        "retrieval_prompt_context": "",
        "recovery_reason": "sql_execution_failed",
        "recovery_diagnosis": {"issue_type": "bad_column"},
        "recovery_avoid": {"wrong_fields": ["bad_column"]},
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.PromptTemplate", _Prompt), patch(
            "app.agent.nodes.generate_sql.StrOutputParser", return_value=object()
        ):
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["current_sql"] == "select order_amount from fact_order limit 100"
    assert "recovery_context" in captured["input_variables"]
    # When recovery fields are present, recovery_context should be non-empty
    assert len(captured["payload"]["recovery_context"]) > 0
    assert "bad_column" in captured["payload"]["recovery_context"]
