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
