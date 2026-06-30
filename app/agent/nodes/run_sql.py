"""
SQL 执行节点

负责执行最终 SQL，并记录查询结果。
它是当前 SQL 闭环的结束节点，执行完成后流程进入 END。
"""

from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_correction_types import SQLExecutionResult
from app.agent.state import DataAgentState
from app.core.log import logger


async def run_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """执行 SQL 并返回结构化执行结果"""

    writer = runtime.stream_writer
    step = "执行SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # 优先读 current_sql，兼容校正后的场景
        sql = state.get("current_sql") or state["sql"]
        dw_mysql_repository = runtime.context["dw_mysql_repository"]

        # 真实数据库访问统一封装在仓储层，节点只负责从状态取 SQL 并触发执行
        result = await dw_mysql_repository.run(sql)
        logger.info(f"SQL执行结果：{result}")
        writer({"type": "progress", "step": step, "status": "success"})
        writer({"type": "result", "data": result})
        execution_result = SQLExecutionResult(
            status="succeeded",
            rows=result,
            error_message=None,
            error_code=None,
            error_location=None,
        )
        return {
            "sql_execution_result": asdict(execution_result),
            "sql_failure_detail": None,
        }
    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "success"})
        execution_result = SQLExecutionResult(
            status="failed",
            rows=[],
            error_message=str(e),
            error_code=None,
            error_location=None,
        )
        return {
            "sql_execution_result": asdict(execution_result),
            "sql_failure_detail": str(e),
        }
