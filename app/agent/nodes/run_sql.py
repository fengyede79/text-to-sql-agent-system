"""
SQL 执行节点

负责执行最终 SQL、生成确定性结果摘要与图表推荐，并记录查询结果。
"""

from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_correction_types import SQLExecutionResult
from app.agent.state import DataAgentState
from app.core.log import logger
from app.runtime.result_analyzer import analyze_query_result


async def run_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """执行 SQL 并返回结构化执行结果与可视化分析元信息"""

    writer = runtime.stream_writer
    step = "执行SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # 优先读 current_sql，兼容校正或 RLS 重写后的场景
        sql = state.get("current_sql") or state["sql"]
        dw_mysql_repository = runtime.context["dw_mysql_repository"]

        result = await dw_mysql_repository.run(sql)
        logger.info(f"SQL执行结果：{result}")

        analysis = analyze_query_result(
            result,
            query=state.get("query", ""),
            sql=sql,
        )
        writer({"type": "progress", "step": step, "status": "success"})
        writer(
            {
                "type": "result",
                "data": {
                    "kind": "query_result",
                    "rows": result,
                    "sql": sql,
                    "summary": analysis["summary"],
                    "chart": analysis["chart"],
                    "rls_applied": state.get("rls_applied_predicates", []),
                },
            }
        )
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
            "result_analysis": analysis,
        }
    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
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
