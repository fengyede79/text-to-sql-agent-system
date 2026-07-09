"""
SQL 生成节点

负责根据用户问题和前面整理出的表结构 指标 日期 数据库环境生成候选 SQL。
本节点只生成 SQL，不做校验和执行，后续会交给 validate_sql 和 run_sql 继续处理。
"""

import yaml
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.sql_tail_contract import normalize_sql_output
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt


def _build_recovery_context(state: DataAgentState) -> str:
    if not state.get("recovery_reason") and not state.get("recovery_diagnosis") and not state.get("recovery_avoid"):
        return "无恢复上下文"
    return yaml.dump(
        {
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "avoid": state.get("recovery_avoid", {}),
            "action": state.get("recovery_action"),
        },
        allow_unicode=True,
        sort_keys=False,
    )

async def generate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """基于已检索和过滤的上下文生成 SQL"""

    writer = runtime.stream_writer
    step = "生成SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # 这些上下文都由前置节点准备完成，模型只在给定表 字段 指标口径范围内生成 SQL
        table_infos = state["table_infos"]
        metric_infos = state["metric_infos"]
        date_info = state["date_info"]
        db_info = state["db_info"]
        query = state["query"]

        prompt = PromptTemplate(
            template=load_prompt("generate_sql"),
            input_variables=[
                "table_infos",
                "metric_infos",
                "retrieval_prompt_context",
                "date_info",
                "db_info",
                "query",
                "recovery_context",
            ],
        )
        # SQL 生成节点只需要纯文本 SQL，不能要求模型输出 JSON 或 Markdown 代码块
        output_parser = StrOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke(
            {
                # YAML 更适合放进提示词：保留嵌套结构 顺序和中文说明，方便模型理解表字段关系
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
                "recovery_context": _build_recovery_context(state),
            }
        )
        logger.info(f"生成的SQL：{result}")
        writer({"type": "progress", "step": step, "status": "success"})

        # Normalize model output through the SQL tail contract
        contract = normalize_sql_output(result)
        base_update = {
            "raw_sql_output": result,
            "sql_output_contract_status": contract.status,
            "sql_output_contract_reason": contract.reason,
            "normalized_sql_candidate": contract.normalized_sql,
        }

        if contract.status != "accepted":
            logger.warning(f"sql output contract violation in generate_sql: {contract.status}")
            return {
                **base_update,
                "sql": "",
                "generated_sql": "",
                "current_sql": "",
                "sql_repair_count": 0,
                "sql_repair_history": [],
                "sql_failure_class": "sql_output_contract_error",
                "sql_failure_detail": contract.reason,
                "sql_tail_failure_stage": "normalize_sql_output",
                "sql_tail_failure_code": contract.status,
                "final_sql": "",
                "final_sql_status": "failed",
                "sql_stopped_reason": None,
            }

        return {
            **base_update,
            "sql": contract.normalized_sql,
            "generated_sql": contract.normalized_sql,
            "current_sql": contract.normalized_sql,
            "sql_repair_count": 0,
            "sql_repair_history": [],
            "sql_failure_class": None,
            "sql_failure_detail": None,
            "final_sql": "",
            "final_sql_status": "",
            "sql_stopped_reason": None,
        }

    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
