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
