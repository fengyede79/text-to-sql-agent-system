"""
字段取值召回节点

负责从字段值全文索引中召回候选取值。
优先利用 SemanticPlan 解析出的结构化 filter_values 直连 Elasticsearch，
并与通用关键词及 LLM 扩展词合并去重，提升过滤条件绑定准确率。
"""

from dataclasses import asdict, replace

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.recall_result_types import merge_recall_hit
from app.agent.state import DataAgentState
from app.core.log import logger
from app.entities.value_info import ValueInfo
from app.prompt.prompt_loader import load_prompt


async def recall_value(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回和用户问题相关的字段取值"""

    writer = runtime.stream_writer
    step = "召回字段取值"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        query = state["query"]
        keywords = list(state["keywords"])
        slot_signals = state.get("semantic_slot_signals") or {}
        slot_filter_values = list(slot_signals.get("filter_values") or [])
        value_es_repository = runtime.context["value_es_repository"]

        logger.info(f"Value ES repository ready: {type(value_es_repository).__name__}")

        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_value_recall"),
            input_variables=["query"],
        )
        output_parser = JsonOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke({"query": query})

        # 槽位过滤值排在最前，优先保障 SemanticPlan 识别出的精确过滤条件直连 ES
        ordered_terms: list[str] = []
        seen_terms: set[str] = set()
        for term in slot_filter_values + list(result or []) + keywords:
            cleaned = str(term).strip()
            if cleaned and cleaned not in seen_terms:
                seen_terms.add(cleaned)
                ordered_terms.append(cleaned)

        value_hits_map = {}
        value_infos_map: dict[str, ValueInfo] = {}
        for keyword in ordered_terms:
            current_hits = await value_es_repository.search_with_scores(keyword)
            for hit in current_hits:
                annotated_hit = replace(
                    hit,
                    matched_keywords=[keyword],
                    match_count=1,
                    score_history=[hit.score],
                )
                if hit.entity_id not in value_hits_map:
                    value_hits_map[hit.entity_id] = annotated_hit
                else:
                    value_hits_map[hit.entity_id] = merge_recall_hit(
                        value_hits_map[hit.entity_id],
                        annotated_hit,
                    )
                value_infos_map[hit.entity_id] = ValueInfo(**value_hits_map[hit.entity_id].payload)

        retrieved_value_infos: list[ValueInfo] = list(value_infos_map.values())
        try:
            recalled_value_hits = [asdict(hit) for hit in value_hits_map.values()]
        except Exception as exc:
            logger.warning(f"degrade recalled_value_hits because aggregation failed: {exc}")
            recalled_value_hits = []
        logger.info(f"检索到字段取值：{list(value_infos_map.keys())}")
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "retrieved_value_infos": retrieved_value_infos,
            "recalled_value_hits": recalled_value_hits,
        }
    except Exception as e:
        import sys
        import traceback

        logger.error(f"{step} failed: {type(e).__name__}: {e}")
        logger.error(f"Full traceback:\n{traceback.format_exc()}")
        if "httpx" in str(type(e)):
            logger.error(f"HTTPX error details: {sys.exc_info()}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
