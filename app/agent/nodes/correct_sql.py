"""
SQL 修正节点

负责在 SQL 校验失败后，结合原问题 原 SQL 数据库错误和完整上下文做最小必要修正
只有 validate_sql 写入错误信息时，LangGraph 才会进入这个分支
"""

import yaml
from dataclasses import asdict
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.sql_correction_types import SQLRepairAttempt, should_stop_repair
from app.agent.sql_tail_contract import normalize_sql_output
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt


async def correct_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """根据分类结果和修复历史，有界修正 SQL"""

    writer = runtime.stream_writer
    step = "校正SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # 从状态读取修复决策所需的上下文
        classifier_result = state.get("sql_classifier_result", {})
        repair_count = state.get("sql_repair_count", 0)
        repair_history = state.get("sql_repair_history", [])
        current_sql = state.get("current_sql") or state["sql"]
        failure_class = state.get("sql_failure_class")
        retryable = classifier_result.get("retryable", False)

        # 评估是否应该停止修复
        stopped_reason = should_stop_repair(
            failure_class=failure_class,
            retryable=retryable,
            repair_count=repair_count,
            repair_history=repair_history,
            current_sql=current_sql,
        )
        if stopped_reason is not None:
            writer({"type": "progress", "step": step, "status": "success"})
            logger.info(f"sql repair stopped: {stopped_reason}")
            return {
                "sql_stopped_reason": stopped_reason,
                "final_sql": current_sql,
                "final_sql_status": "failed",
                "sql_repair_count": repair_count,
            }

        # 校正 SQL 仍然需要完整上下文，避免模型只根据报错修语法却改丢业务语义
        table_infos = state["table_infos"]
        metric_infos = state["metric_infos"]
        date_info = state["date_info"]
        db_info = state["db_info"]
        query = state["query"]
        error = state.get("error") or state.get("sql_failure_detail")

        prompt = PromptTemplate(
            template=load_prompt("correct_sql"),
            input_variables=[
                "table_infos",
                "metric_infos",
                "retrieval_prompt_context",
                "date_info",
                "db_info",
                "query",
                "sql",
                "error",
            ],
        )
        output_parser = StrOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke(
            {
                "table_infos": yaml.dump(
                    table_infos, allow_unicode=True, sort_keys=False
                ),
                "metric_infos": yaml.dump(
                    metric_infos, allow_unicode=True, sort_keys=False
                ),
                "retrieval_prompt_context": state.get("retrieval_prompt_context", ""),
                "date_info": yaml.dump(date_info, allow_unicode=True, sort_keys=False),
                "db_info": yaml.dump(db_info, allow_unicode=True, sort_keys=False),
                "query": query,
                "sql": current_sql,
                "error": error,
            }
        )

        logger.info(f"校正后的SQL：{result}")
        writer({"type": "progress", "step": step, "status": "success"})

        # Normalize repair output through the SQL tail contract
        contract = normalize_sql_output(result)
        if contract.status != "accepted":
            logger.warning(f"sql output contract violation in correct_sql: {contract.status}")
            return {
                "raw_sql_output": result,
                "sql_output_contract_status": contract.status,
                "sql_output_contract_reason": contract.reason,
                "normalized_sql_candidate": "",
                "sql_stopped_reason": "mixed_output_contract_failure",
                "final_sql": "",
                "final_sql_status": "failed",
                "sql_tail_failure_stage": "correct_sql",
                "sql_tail_failure_code": contract.status,
            }

        # 记录修复历史
        attempt = SQLRepairAttempt(
            attempt=repair_count + 1,
            input_sql=current_sql,
            failure_class=failure_class,
            repair_strategy=classifier_result.get("classifier_summary", "repair_sql"),
            output_sql=contract.normalized_sql,
            execution_status="repaired",
        )
        return {
            **({
                "raw_sql_output": result,
                "sql_output_contract_status": contract.status,
                "sql_output_contract_reason": contract.reason,
                "normalized_sql_candidate": contract.normalized_sql,
            }),
            "sql": contract.normalized_sql,
            "current_sql": contract.normalized_sql,
            "sql_repair_count": repair_count + 1,
            "sql_repair_history": repair_history + [asdict(attempt)],
            "sql_stopped_reason": None,
        }
    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
