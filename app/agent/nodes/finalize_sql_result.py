import hashlib

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def finalize_sql_result(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "完成SQL结果"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        execution_result = state.get("sql_execution_result", {})
        current_sql = state.get("current_sql") or state.get("sql", "")
        succeeded = execution_result.get("status") == "succeeded"
        final_status = "succeeded" if succeeded else "failed"

        # 构建校正总结
        initial_sql = state.get("generated_sql") or state.get("sql", "")
        final_sql = current_sql
        repair_history = state.get("sql_repair_history", [])
        failure_class_sequence = [
            item.get("failure_class")
            for item in repair_history
            if item.get("failure_class") is not None
        ]
        sql_correction_summary = {
            "repair_attempt_count": state.get("sql_repair_count", 0),
            "failure_class_sequence": failure_class_sequence,
            "stopped_reason": state.get("sql_stopped_reason"),
            "was_repaired": state.get("sql_repair_count", 0) > 0,
            "initial_sql_hash": hashlib.sha256(initial_sql.encode("utf-8")).hexdigest() if initial_sql else "",
            "final_sql_hash": hashlib.sha256(final_sql.encode("utf-8")).hexdigest() if final_sql else "",
            "validation_error_count": len(state.get("sql_validation_result", {}).get("validation_errors", [])),
            "execution_error_count": 1 if execution_result.get("status") == "failed" else 0,
        }

        writer({"type": "progress", "step": step, "status": "success"})
        logger.info(f"sql correction finalized with status={final_status}")

        # Determine tail outcome
        failure_class = state.get("sql_failure_class")
        stopped_reason = state.get("sql_stopped_reason")
        if succeeded:
            tail_outcome = "success"
        elif failure_class == "sql_safety_error":
            tail_outcome = "safe_reject"
        elif failure_class == "sql_output_contract_error":
            tail_outcome = "contract_reject"
        elif stopped_reason == "repeated_non_progress":
            tail_outcome = "repair_exhausted"
        elif stopped_reason == "repair_budget_exhausted":
            tail_outcome = "repair_exhausted"
        elif stopped_reason == "mixed_output_contract_failure":
            tail_outcome = "contract_reject"
        elif final_status == "failed":
            tail_outcome = "validation_reject"
        else:
            tail_outcome = ""

        return {
            "final_sql": final_sql,
            "final_sql_status": final_status,
            "sql_correction_summary": sql_correction_summary,
            "sql_tail_outcome": tail_outcome,
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
