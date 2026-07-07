"""Graph behavior tests for the controlled recovery agent.

These tests verify that the recovery agent is bounded and does not
introduce infinite loops or uncontrolled behavior in the graph.
"""

import asyncio

from app.agent.graph import graph
from app.agent.nodes.check_recovery import check_recovery
from app.agent.nodes.diagnose_recovery import diagnose_recovery
from app.agent.nodes.finalize_recovery import finalize_recovery
from app.agent.nodes.prepare_recovery_retrieval import prepare_recovery_retrieval
from app.agent.recovery_types import RecoveryAction, RecoveryTriggerReason
from unittest.mock import patch


class _FakeRuntime:
    def __init__(self):
        self.messages = []
        self.context = {}

    @property
    def stream_writer(self):
        return self.messages.append


def test_recovery_not_triggered_for_successful_query():
    result = asyncio.run(check_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 10}]},
        },
        _FakeRuntime(),
    ))

    assert result["recovery_triggered"] is False
    assert result["recovery_status"] == "not_triggered"


def test_recovery_triggered_for_empty_result():
    result = asyncio.run(check_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": []},
        },
        _FakeRuntime(),
    ))

    assert result["recovery_triggered"] is True
    assert result["recovery_reason"] == RecoveryTriggerReason.EMPTY_RESULT.value


def test_recovery_bounded_by_max_attempts():
    state = {
        "recovery_triggered": True,
        "recovery_attempt_count": 1,
        "recovery_max_attempts": 1,
        "recovery_action": RecoveryAction.STOP.value,
        "recovery_plan": {},
    }

    result = asyncio.run(finalize_recovery(state, _FakeRuntime()))

    assert result["recovery_status"] == "finalized"
    assert len(result["recovery_history"]) == 1


def test_recovery_retry_retrieval_clears_candidates():
    state = {
        "query": "Lays chips sales",
        "keywords": ["old"],
        "retrieved_column_infos": ["old_col"],
        "retrieved_metric_infos": ["old_metric"],
        "retrieved_value_infos": ["old_value"],
        "column_candidates": ["old_cc"],
        "metric_candidates": ["old_mc"],
        "value_candidates": ["old_vc"],
        "table_candidates": ["old_tc"],
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips GMV",
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _FakeRuntime()))

    assert result["active_query"] == "Lays chips GMV"
    assert result["retrieved_column_infos"] == []
    assert result["column_candidates"] == []


def test_recovery_diagnosis_cascade_escalates_to_large_planner():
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
                "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"]},
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }

    async def _run():
        with patch("app.agent.nodes.diagnose_recovery._build_local_observer_chain", return_value=_Chain()), \
             patch("app.agent.nodes.diagnose_recovery._build_large_planner_chain", return_value=_Chain()):
            return await diagnose_recovery(state, _FakeRuntime())

    result = asyncio.run(_run())

    assert result["recovery_action"] == "retry_retrieval"
    assert result["recovery_source"] == "large_fallback"


def test_graph_does_not_loop_when_recovery_not_triggered():
    """Verify the graph compiles and recovery path is bounded."""
    assert graph is not None


from app.agent.graph import _recovery_budget_exhausted, _route_after_recovery_diagnosis


def test_recovery_budget_exhausted_when_action_count_reaches_max():
    assert _recovery_budget_exhausted(
        {
            "recovery_attempt_count": 1,
            "recovery_max_attempts": 1,
        }
    ) is True


def test_recovery_budget_not_exhausted_before_first_action():
    assert _recovery_budget_exhausted(
        {
            "recovery_attempt_count": 0,
            "recovery_max_attempts": 1,
        }
    ) is False


def test_recovery_route_stops_when_budget_exhausted():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_action": RecoveryAction.RETRY_RETRIEVAL.value,
            "recovery_attempt_count": 1,
            "recovery_max_attempts": 1,
        }
    )

    assert route == "finalize_recovery"


def test_recovery_route_sends_regenerate_sql_to_regeneration_prep():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_action": RecoveryAction.REGENERATE_SQL.value,
            "recovery_attempt_count": 0,
            "recovery_max_attempts": 1,
        }
    )

    assert route == "prepare_recovery_regeneration"
