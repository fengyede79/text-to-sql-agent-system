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
        writer({"type": "progress", "step": step, "status": "success"})
        logger.info(f"sql correction finalized with status={final_status}")
        return {
            "final_sql": current_sql,
            "final_sql_status": final_status,
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
