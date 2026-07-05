"""
表信息过滤节点

负责在合并后的候选表结构中筛选出当前问题真正需要的表和字段
这里让大模型只返回“保留哪些表和字段”的选择结果，真正的结构裁剪仍由程序完成
"""

import yaml
from copy import deepcopy
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.state import DataAgentState, RetrievalCandidateState, TableInfoState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt


def _column_names(table_info: TableInfoState) -> set[str]:
    return {column_info["name"] for column_info in table_info["columns"]}


def _copy_columns_by_name(table_info: TableInfoState, names: set[str]):
    return [
        deepcopy(column_info)
        for column_info in table_info["columns"]
        if column_info["name"] in names
    ]


def _join_key_names(table_info: TableInfoState) -> set[str]:
    return {
        column_info["name"]
        for column_info in table_info["columns"]
        if column_info.get("role") == "join_key"
        or column_info["name"].endswith("_id")
        or column_info["name"] == "id"
    }


def _selected_filter_table_names(
    state: DataAgentState,
    original_by_name: dict[str, TableInfoState],
) -> dict[str, set[str]]:
    selection = state.get("retrieval_selection_result", {})
    selected_tables = selection.get("selected_tables", [])
    table_name_by_id = {
        item.get("entity_id"): item.get("entity_name")
        for item in selected_tables
        if item.get("entity_id") and item.get("entity_name")
    }
    required: dict[str, set[str]] = {}
    for item in selection.get("selected_filters", []):
        candidate: RetrievalCandidateState = item
        bound_column = candidate.get("bound_column_name")
        if not bound_column:
            continue
        table_id = candidate.get("sql_hints", {}).get("table_id")
        table_name = table_name_by_id.get(table_id) or table_id
        if not table_name or table_name not in original_by_name:
            continue
        required.setdefault(table_name, set()).add(bound_column)
    return required


def restore_required_filter_tables(
    *,
    filtered_table_infos: list[TableInfoState],
    original_table_infos: list[TableInfoState],
    state: DataAgentState,
) -> list[TableInfoState]:
    original_by_name = {table_info["name"]: table_info for table_info in original_table_infos}
    restored = [deepcopy(table_info) for table_info in filtered_table_infos]
    restored_by_name = {table_info["name"]: table_info for table_info in restored}

    for table_info in restored:
        needed_join_keys = _join_key_names(original_by_name.get(table_info["name"], table_info))
        existing = _column_names(table_info)
        table_info["columns"].extend(
            _copy_columns_by_name(
                original_by_name[table_info["name"]],
                needed_join_keys - existing,
            )
            if table_info["name"] in original_by_name
            else []
        )

    for table_name, required_columns in _selected_filter_table_names(state, original_by_name).items():
        original = original_by_name[table_name]
        needed_columns = required_columns | _join_key_names(original)
        if table_name not in restored_by_name:
            restored_table = deepcopy(original)
            restored_table["columns"] = _copy_columns_by_name(original, needed_columns)
            restored.append(restored_table)
            restored_by_name[table_name] = restored_table
            continue

        existing = _column_names(restored_by_name[table_name])
        restored_by_name[table_name]["columns"].extend(
            _copy_columns_by_name(original, needed_columns - existing)
        )

    return restored


async def filter_table(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """根据用户问题裁剪候选表结构上下文"""

    writer = runtime.stream_writer
    step = "过滤表信息"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        query = state["query"]
        table_infos: list[TableInfoState] = state["table_infos"]

        # table_infos 是嵌套结构，转成 YAML 后更适合放进提示词，也保留中文字段说明
        prompt = PromptTemplate(
            template=load_prompt("filter_table_info"),
            input_variables=["query", "table_infos"],
        )
        # filter_table_info prompt 要求模型只输出 JSON 对象：表名 -> 字段名列表
        output_parser = JsonOutputParser()
        # LCEL 管道：填充提示词 -> 调用模型 -> 解析 JSON
        chain = prompt | llm | output_parser

        result = await chain.ainvoke(
            {
                "query": query,
                "table_infos": yaml.dump(
                    table_infos, allow_unicode=True, sort_keys=False
                ),
            }
        )
        # 模型只负责选择，程序根据选择结果从原始 TableInfoState 中裁剪，避免模型重写复杂结构出错
        filtered_table_infos: list[TableInfoState] = []
        for table_info in table_infos:
            if table_info["name"] in result:
                filtered_table_info = deepcopy(table_info)
                filtered_table_info["columns"] = [
                    column_info
                    for column_info in filtered_table_info["columns"]
                    if column_info["name"] in result[filtered_table_info["name"]]
                ]
                filtered_table_infos.append(filtered_table_info)

        filtered_table_infos = restore_required_filter_tables(
            filtered_table_infos=filtered_table_infos,
            original_table_infos=table_infos,
            state=state,
        )

        logger.info(
            f"过滤后的表信息：{[filtered_table_info['name'] for filtered_table_info in filtered_table_infos]}"
        )
        writer({"type": "progress", "step": step, "status": "success"})
        return {"table_infos": filtered_table_infos}

    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
